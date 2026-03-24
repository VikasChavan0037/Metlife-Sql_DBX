import { lazy, Suspense, useEffect, useMemo, useRef, useState } from 'react';
import {
  Activity,
  AlertTriangle,
  ArrowLeftRight,
  ArrowRight,
  CheckCircle2,
  ClipboardCheck,
  Database,
  Download,
  FileText,
  FlaskConical,
  Loader2,
  Search,
  Sparkles,
  Upload,
} from 'lucide-react';
import { api, cn, uploadFiles } from '../lib/utils';

type Phase = 'upload' | 'discover' | 'convert' | 'review' | 'test';

interface FileEntry {
  filename: string;
  lines: number;
  status: string;
  review_queue_count?: number;
}

interface Report {
  metadata: Record<string, unknown>;
  sections: Array<{ id: number; title: string; description: string; status: string; data: unknown }>;
  score: number;
  mapping_trace_summary?: any[];
  conversion_explanation?: any;
  score_explanation?: any;
  review_queue_summary?: any;
  cte_lineage_summary?: any;
  rationalization_markdown?: string;
  run_log?: any[];
  auto_applied_recommendations?: any[];
  first_pass_metrics?: any;
}

const formatLabel = (value: string) => value.replace(/_/g, ' ').replace(/\b\w/g, (char) => char.toUpperCase());
const LazyCteLineageGraph = lazy(() => import('./CteLineageGraph'));

const toLocalTime = (value?: string) => {
  if (!value) return '';
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return value;
  return parsed.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' });
};

const summarizeRunLog = (items: any[] = []) => {
  if (!items.length) {
    return { durationLabel: '', finalMessage: '', startedAt: '' };
  }
  const startedAt = items[0]?.timestamp || '';
  const endedAt = items[items.length - 1]?.timestamp || startedAt;
  const start = new Date(startedAt).getTime();
  const end = new Date(endedAt).getTime();
  const durationSeconds = Number.isFinite(start) && Number.isFinite(end) ? Math.max(0, Math.round((end - start) / 1000)) : null;
  return {
    durationLabel: durationSeconds === null ? '' : durationSeconds < 60 ? `${durationSeconds}s` : `${Math.floor(durationSeconds / 60)}m ${durationSeconds % 60}s`,
    finalMessage: items[items.length - 1]?.message || '',
    startedAt: toLocalTime(startedAt),
  };
};

const extractSourceTable = (item: any) => {
  const span = String(item?.source_span || '').trim();
  if (span.includes(':')) {
    return span.split(':')[0].split('.').pop()?.toUpperCase() || '';
  }
  if (span.includes('.')) {
    const parts = span.split('.');
    return parts.length >= 2 ? parts[parts.length - 2].toUpperCase() : '';
  }
  const title = String(item?.title || '');
  const match = title.match(/([A-Z0-9_]+):/i);
  return match?.[1]?.toUpperCase() || '';
};

const currentRouteForItem = (item: any, routeResolutions: any[] = []) => {
  const sourceTable = extractSourceTable(item);
  if (!sourceTable) return null;
  const match = routeResolutions.find((entry: any) => String(entry?.source_table || '').split('.').pop()?.toUpperCase() === sourceTable);
  if (!match) return null;
  return {
    sourceTable,
    resolvedTarget: match.resolved_target || '',
    routeResolution: match.route_resolution || '',
    requiredTargets: match.required_targets || [],
  };
};

const describeReviewItem = (item: any, routeInfo: any) => {
  if (item?.reviewer_what || item?.reviewer_decision || item?.reviewer_recommendation) {
    return {
      what: item?.reviewer_what || 'The compiler surfaced a review item that still needs human confirmation.',
      ask: item?.reviewer_decision || 'Choose whether to apply this to the current file or turn it into a reusable rule.',
      recommendation: item?.reviewer_recommendation || item?.summary || 'Review the surfaced recommendation and confirm the intended behavior.',
    };
  }
  const category = String(item?.category || '').toLowerCase();
  if (category === 'missing_join_path') {
    return {
      what: 'The current source field appears to need a different target path than the route the compiler is using.',
      ask: 'Confirm whether this should stay as a local review note or be submitted as a reusable join-path rule.',
      recommendation: routeInfo?.resolvedTarget
        ? `The current route is ${routeInfo.resolvedTarget}. If that route is correct, submit a reusable join-path rule instead of changing the SQL directly.`
        : 'Submit a reusable join-path rule if this pattern is expected to recur.',
    };
  }
  if (String(item?.review_type || '').toLowerCase() === 'multi_target_route') {
    return {
      what: 'The compiler found multiple valid target tables for this source table.',
      ask: 'Choose the target route you want the compiler to use for this file, or submit the preferred route as a reusable rule.',
      recommendation: routeInfo?.resolvedTarget ? `Current route: ${routeInfo.resolvedTarget}. Confirm it or choose a different target below.` : 'Choose the target that matches the business grain of the query.',
    };
  }
  if (String(item?.review_type || '').toLowerCase() === 'dbx_optimization') {
    return {
      what: 'This is a Databricks tuning suggestion, not a correctness blocker.',
      ask: 'Keep it as a tuning note or submit it as reusable guidance if it should be tracked globally.',
      recommendation: 'You do not need to act on this to complete the correctness review.',
    };
  }
  return {
    what: 'The compiler surfaced a review item that still needs human confirmation.',
    ask: 'Apply it to this file, submit a reusable rule, or record a review note.',
    recommendation: item?.summary || 'Review the recommendation and confirm the intended target behavior.',
  };
};

const summarizeDecisionEffect = (resolutionType: string) => {
  if (resolutionType === 'runtime_override' || resolutionType === 'unsupported_field') {
    return 'Changes the generated SQL for the current file.';
  }
  if (resolutionType === 'governance_patch') {
    return 'Stages a reusable rule candidate and may also change the current file if an override value is present.';
  }
  if (resolutionType === 'optimization_advisory') {
    return 'Keeps this as a tuning note only. It does not change the generated SQL.';
  }
  return 'Records reviewer intent or metadata without changing the generated SQL.';
};

const summarizeRecommendationChoice = (item: any, decisionDraft: any, overrideDrafts: Record<string, string>, resolutionTypeLookup: Record<string, any>) => {
  const resolutionType = decisionDraft?.resolution_type || item?.default_resolution_type || '';
  if (!resolutionType) return null;
  const label = resolutionTypeLookup?.[resolutionType]?.label || formatLabel(resolutionType);
  const overrideKey = decisionDraft?.override_key || item?.default_override_key || item?.override_key || '';
  const overrideValue = overrideKey ? (overrideDrafts[overrideKey] || decisionDraft?.override_value || item?.default_override_value || '') : (decisionDraft?.override_value || item?.default_override_value || '');
  const scope = decisionDraft?.promote_to_kb ? 'Reusable candidate' : 'Current file only';
  return {
    label,
    scope,
    effect: summarizeDecisionEffect(resolutionType),
    value: overrideKey && overrideValue ? `${overrideKey} -> ${overrideValue}` : '',
  };
};

const DetailValue = ({ value, depth = 0 }: { value: unknown; depth?: number }) => {
  if (value === null || value === undefined || value === '') {
    return <p className="text-[11px] text-gray-400">n/a</p>;
  }

  if (typeof value === 'string') {
    return <p className="text-[11px] text-gray-700 whitespace-pre-wrap break-words">{value}</p>;
  }

  if (typeof value === 'number' || typeof value === 'boolean') {
    return <p className="text-[11px] text-gray-700">{String(value)}</p>;
  }

  if (Array.isArray(value)) {
    if (!value.length) {
      return <p className="text-[11px] text-gray-400">No items.</p>;
    }
    return (
      <div className="space-y-2">
        {value.slice(0, 12).map((item, index) => (
          <div key={`${depth}-${index}`} className="rounded-lg border border-gray-100 bg-white p-3">
            <p className="text-[10px] font-bold uppercase text-gray-400 mb-2">Item {index + 1}</p>
            <DetailValue value={item} depth={depth + 1} />
          </div>
        ))}
        {value.length > 12 && <p className="text-[11px] text-gray-500">+{value.length - 12} more items</p>}
      </div>
    );
  }

  const entries = Object.entries(value as Record<string, unknown>).filter(([, entryValue]) => entryValue !== undefined);
  if (!entries.length) {
    return <p className="text-[11px] text-gray-400">No details.</p>;
  }

  return (
    <div className="space-y-2">
      {entries.map(([key, entryValue]) => {
        const primitive = entryValue === null || ['string', 'number', 'boolean'].includes(typeof entryValue);
        return (
          <div key={`${depth}-${key}`} className={cn('rounded-lg p-3', depth === 0 ? 'border border-gray-100 bg-white' : 'bg-gray-50')}>
            <p className="text-[10px] font-bold uppercase text-gray-400 mb-1">{formatLabel(key)}</p>
            {primitive ? <DetailValue value={entryValue} depth={depth + 1} /> : <DetailValue value={entryValue} depth={depth + 1} />}
          </div>
        );
      })}
    </div>
  );
};

const JsonPanel = ({ title, value, tone = 'default' }: { title: string; value: unknown; tone?: 'default' | 'success' | 'warning' }) => (
  <div className={cn('card', tone === 'success' && 'border-green-200', tone === 'warning' && 'border-orange-200')}>
    <h3 className={cn('text-sm font-bold mb-3', tone === 'success' ? 'text-green-700' : tone === 'warning' ? 'text-orange-700' : 'text-gray-800')}>{title}</h3>
    {typeof value === 'string' ? (
      <pre className={cn('text-[10px] font-mono rounded-xl p-4 overflow-auto max-h-[320px] whitespace-pre-wrap', tone === 'success' ? 'bg-green-50' : tone === 'warning' ? 'bg-orange-50' : 'bg-gray-50')}>
        {value}
      </pre>
    ) : (
      <div className={cn('rounded-xl p-3 max-h-[360px] overflow-auto', tone === 'success' ? 'bg-green-50' : tone === 'warning' ? 'bg-orange-50' : 'bg-gray-50')}>
        <DetailValue value={value} />
      </div>
    )}
  </div>
);

const DecisionImpactCard = ({ value }: { value: any }) => {
  if (!value || !Object.keys(value).length) return null;
  return (
    <div className="card border-orange-200 bg-orange-50/20">
      <div className="flex items-start justify-between gap-4 mb-3">
        <div>
          <h3 className="text-sm font-bold text-orange-800">Decision Impact Summary</h3>
          <p className="text-[11px] text-orange-700 mt-1">{value.summary || 'No decision impact summary available.'}</p>
        </div>
        <span className={cn('text-[10px] font-bold uppercase px-2 py-0.5 rounded-full', value.review_ready ? 'bg-green-100 text-green-700' : 'bg-orange-100 text-orange-700')}>
          {value.review_ready ? 'review ready' : 'not ready'}
        </span>
      </div>
      <div className="grid grid-cols-2 lg:grid-cols-5 gap-3 mb-3">
        {[
          { label: 'Score', value: Math.round(value.current_score || 0) },
          { label: 'Applied Decisions', value: value.applied_decision_count || 0 },
          { label: 'Applied Transforms', value: value.applied_transform_count || 0 },
          { label: 'Blockers', value: value.remaining_blocker_count || 0 },
          { label: 'Execution', value: value.execution_match === true ? 'PASS' : value.execution_match === false ? 'FAIL' : 'n/a' },
        ].map((item) => (
          <div key={item.label} className="rounded-xl bg-white border border-orange-100 p-3 text-center">
            <p className="text-xl font-black text-orange-700">{item.value}</p>
            <p className="text-[10px] font-bold uppercase text-gray-500 mt-1">{item.label}</p>
          </div>
        ))}
      </div>
      <div className="space-y-3">
        {value.accuracy_ceiling_reason && (
          <div className="rounded-xl bg-white border border-orange-100 p-3">
            <p className="text-[10px] font-bold uppercase text-orange-700">Why Accuracy Is Capped</p>
            <p className="text-xs text-gray-700 mt-1">{value.accuracy_ceiling_reason}</p>
          </div>
        )}
        {value.missing_governed_rules?.length > 0 && (
          <div className="rounded-xl bg-white border border-orange-100 p-3">
            <p className="text-[10px] font-bold uppercase text-orange-700 mb-2">Missing Governed Rules</p>
            <div className="space-y-2">
              {value.missing_governed_rules.map((item: any, index: number) => (
                <div key={`${item.rule_family}-${index}`} className="text-xs text-gray-700">
                  <span className="font-bold">{item.rule_family}</span>
                  {item.source_span ? ` | ${item.source_span}` : ''}
                  {(item.state || item.source || item.active_scope) ? (
                    <p className="text-[11px] text-gray-500 mt-1">
                      {item.state || 'state n/a'} | {item.source || 'source n/a'} | {item.active_scope || 'scope n/a'}
                      {item.route_context ? ` | active route ${item.route_context}` : ''}
                    </p>
                  ) : null}
                  {item.reason ? <p className="text-[11px] text-gray-500 mt-1">{item.reason}</p> : null}
                </div>
              ))}
            </div>
          </div>
        )}
        {value.recommended_next_actions?.length > 0 && (
          <div className="rounded-xl bg-white border border-orange-100 p-3">
            <p className="text-[10px] font-bold uppercase text-orange-700 mb-2">Recommended Next Actions</p>
            <div className="space-y-1">
              {value.recommended_next_actions.map((item: string) => (
                <p key={item} className="text-xs text-gray-700">{item}</p>
              ))}
            </div>
          </div>
        )}
      </div>
    </div>
  );
};

const parseOptimizationPatch = (item: any) => {
  let payload: any = {};
  try {
    payload = item?.value ? JSON.parse(item.value) : {};
  } catch {
    payload = {};
  }
  return {
    ...item,
    finding_id: payload.finding_id || item?.review_key || '',
    category: payload.category || 'unknown',
    severity: payload.severity || 'unknown',
    source: payload.source || 'unknown',
    issue: payload.issue || '',
    recommendation: payload.recommendation || '',
  };
};

const OptimizationAdvisoryCard = ({ findings, patches, decisions }: { findings: any[]; patches: any[]; decisions: any[] }) => {
  if (!findings.length && !patches.length && !decisions.length) return null;
  const pendingGovernance = decisions.filter((item) => item.review_type === 'dbx_optimization' && item.scope === 'global' && item.status === 'pending_governance').length;
  const published = decisions.filter((item) => item.review_type === 'dbx_optimization' && item.scope === 'global' && item.status === 'published').length;
  return (
    <div className="card border-[#E6D5C3] bg-[#FFF8F0]">
      <div className="flex items-start justify-between gap-4 mb-3">
        <div>
          <h3 className="text-sm font-bold text-gray-800 flex items-center gap-2"><Sparkles className="w-4 h-4 text-[#E8732A]" /> Databricks Tuning Opportunities</h3>
          <p className="text-[11px] text-gray-600 mt-1">These are advisory tuning suggestions for Databricks SQL. They do not mean the conversion is wrong, and they do not rewrite the SQL automatically.</p>
        </div>
        <span className="text-[10px] font-bold uppercase px-2 py-0.5 rounded-full bg-[#FFF3EE] text-[#E8732A]">advisory only</span>
      </div>
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 mb-3">
        {[
          { label: 'Findings', value: findings.length },
          { label: 'Accepted', value: patches.length },
          { label: 'Pending Governance', value: pendingGovernance },
          { label: 'Published', value: published },
        ].map((item) => (
          <div key={item.label} className="rounded-xl bg-white border border-[#E6D5C3] p-3 text-center">
            <p className="text-xl font-black text-[#E8732A]">{item.value}</p>
            <p className="text-[10px] font-bold uppercase text-gray-500 mt-1">{item.label}</p>
          </div>
        ))}
      </div>
      {patches.length > 0 && (
        <div className="space-y-2">
          {patches.slice(0, 4).map((item) => (
            <div key={item.review_key || item.key} className="rounded-xl bg-white border border-[#E6D5C3] p-3">
              <p className="text-xs font-bold text-gray-800">{item.finding_id}</p>
              <p className="text-[11px] text-gray-500 mt-1">{item.category} | {item.severity} | {item.source}</p>
              {item.issue && <p className="text-[11px] text-gray-700 mt-2">{item.issue}</p>}
            </div>
          ))}
        </div>
      )}
      {!patches.length && findings.length > 0 && (
        <div className="space-y-2">
          {findings.slice(0, 4).map((item) => (
            <div key={item.finding_id} className="rounded-xl bg-white border border-[#E6D5C3] p-3">
              <p className="text-xs font-bold text-gray-800">{item.finding_id}</p>
              <p className="text-[11px] text-gray-500 mt-1">{item.category} | {item.severity} | {item.source}</p>
              {item.issue && <p className="text-[11px] text-gray-700 mt-2">{item.issue}</p>}
              {item.recommendation && <p className="text-[11px] text-[#E8732A] mt-2">{item.recommendation}</p>}
            </div>
          ))}
        </div>
      )}
    </div>
  );
};

const TextListCard = ({ title, items, tone = 'default', emptyText }: { title: string; items: Array<{ key: string; title: string; meta?: string; body?: string; lines?: string[] }>; tone?: 'default' | 'warning' | 'success'; emptyText?: string }) => {
  if (!items.length && !emptyText) return null;
  return (
    <div className={cn('card', tone === 'warning' && 'border-orange-200 bg-orange-50/20', tone === 'success' && 'border-green-200 bg-green-50/20')}>
      <h3 className={cn('text-sm font-bold mb-3', tone === 'warning' ? 'text-orange-800' : tone === 'success' ? 'text-green-800' : 'text-gray-800')}>{title}</h3>
      {!items.length ? (
        <p className="text-xs text-gray-500">{emptyText}</p>
      ) : (
        <div className="space-y-3">
          {items.map((item) => (
            <div key={item.key} className="rounded-xl border border-gray-100 bg-white p-3">
              <p className="text-xs font-bold text-gray-800">{item.title}</p>
              {item.meta && <p className="text-[11px] text-gray-500 mt-1">{item.meta}</p>}
              {item.body && <p className="text-[11px] text-gray-700 mt-2">{item.body}</p>}
              {item.lines?.length ? (
                <div className="mt-2 space-y-1">
                  {item.lines.map((line) => (
                    <p key={line} className="text-[11px] text-gray-600">{line}</p>
                  ))}
                </div>
              ) : null}
            </div>
          ))}
        </div>
      )}
    </div>
  );
};

const ReviewDeltaCard = ({ value }: { value: any }) => {
  if (!value || !Object.keys(value).length) return null;
  return (
    <div className="card border-orange-200 bg-orange-50/20">
      <h3 className="text-sm font-bold text-orange-800 mb-3">Review Delta Summary</h3>
      <p className="text-[11px] text-orange-700">{value.summary || 'No delta summary available.'}</p>
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 mt-3">
        {[
          { label: 'Previous Score', value: Math.round(value.previous_score || 0) },
          { label: 'Current Score', value: Math.round(value.current_score || 0) },
          { label: 'Changed Lines', value: value.changed_line_count || 0 },
          { label: 'Changed Patches', value: (value.changed_patch_keys || []).length },
        ].map((item) => (
          <div key={item.label} className="rounded-xl bg-white border border-orange-100 p-3 text-center">
            <p className="text-xl font-black text-orange-700">{item.value}</p>
            <p className="text-[10px] font-bold uppercase text-gray-500 mt-1">{item.label}</p>
          </div>
        ))}
      </div>
      {(value.changed_patch_keys || []).length > 0 && (
        <div className="mt-3">
          <p className="text-[10px] font-bold uppercase text-orange-700 mb-2">Changed Patch Keys</p>
          <div className="flex flex-wrap gap-2">
            {(value.changed_patch_keys || []).slice(0, 10).map((item: string) => (
              <span key={item} className="text-[10px] font-bold px-2 py-1 rounded-full bg-white border border-orange-100 text-orange-700">{item}</span>
            ))}
          </div>
        </div>
      )}
    </div>
  );
};

const ScenarioPlanCard = ({ value, title }: { value: any; title: string }) => {
  const scenarios = value?.scenarios || [];
  if (!scenarios.length) return null;
  return (
    <div className="card border-orange-200 bg-orange-50/20">
      <h3 className="text-sm font-bold text-orange-800 mb-3">{title}</h3>
      <p className="text-[11px] text-orange-700 whitespace-pre-wrap mb-3">
        {value?.narrative || `This run uses ${value?.scenario_count || scenarios.length} scenarios to compare the legacy and converted query behavior.`}
      </p>
      <div className="space-y-3">
        {scenarios.slice(0, 8).map((item: any) => (
          <div key={item.code} className="rounded-xl border border-orange-100 bg-white p-3">
            <p className="text-xs font-bold text-gray-800">{item.label || item.code}</p>
            {(item.reason || item.agent_reason || item.evidence) && <p className="text-[11px] text-gray-700 mt-2">{item.reason || item.agent_reason || item.evidence}</p>}
            {item.required_tables?.length ? <p className="text-[11px] text-gray-500 mt-2">Tables: {item.required_tables.slice(0, 6).join(', ')}</p> : null}
            {item.assertions?.length ? <p className="text-[11px] text-gray-500 mt-2">Checks: {item.assertions.slice(0, 5).join(', ')}</p> : null}
          </div>
        ))}
      </div>
    </div>
  );
};

const CteDependencyGraphCard = ({ ctes, summary }: { ctes: any[]; summary?: any }) => {
  if (!ctes?.length) return null;
  const finalSelectDependencies = (summary?.final_select_dependencies || []).map((value: string) => String(value || '').trim()).filter(Boolean);
  return (
    <div className="card">
      <h3 className="text-sm font-bold text-gray-800 mb-3">CTE Dependency Graph</h3>
      <p className="text-[11px] text-gray-500 mb-4">This graph shows deterministic CTE-to-CTE dependencies and the final-select inputs resolved from the root query scope. The semantic notes below use bounded LLM interpretation on top of those literal edges.</p>
      <div className="rounded-xl border border-gray-100 bg-white overflow-hidden" style={{ height: `${Math.max(360, (ctes.length + (finalSelectDependencies.length ? 1 : 0)) * 88)}px` }}>
        <Suspense
          fallback={(
            <div className="h-full flex items-center justify-center text-sm text-gray-500">
              <Loader2 className="w-4 h-4 animate-spin mr-2" /> Loading lineage graph...
            </div>
          )}
        >
          <LazyCteLineageGraph ctes={ctes} finalSelectDependencies={finalSelectDependencies} />
        </Suspense>
      </div>
      {finalSelectDependencies.length > 0 ? (
        <p className="text-[11px] text-gray-600 mt-4">
          Final select inputs: <span className="font-semibold">{finalSelectDependencies.join(', ')}</span>
        </p>
      ) : null}
      {summary?.semantic_summary ? (
        <div className="rounded-xl border border-[#E6D5C3] bg-[#FFF8F0] p-3 mt-4">
          <p className="text-[10px] font-bold uppercase text-[#B5485D] mb-1">Semantic flow summary</p>
          <p className="text-[11px] text-gray-700">{summary.semantic_summary}</p>
        </div>
      ) : null}
      {summary?.summary ? <p className="text-[11px] text-gray-600 mt-4">{summary.summary}</p> : null}
      {(summary?.semantic_layers?.length || summary?.layers?.length) ? (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-3 mt-4">
          {(summary.semantic_layers?.length ? summary.semantic_layers : summary.layers).map((layer: any, index: number) => (
            <div key={`layer-${layer.level ?? layer.kind ?? 'semantic'}-${index}`} className="rounded-xl border border-gray-100 bg-white p-3">
              <div className="flex items-center justify-between gap-3">
                <p className="text-xs font-bold text-gray-800">{layer.title}</p>
                <ReviewStateChip
                  label={summary.semantic_layers?.length ? (layer.kind || 'semantic') : `Layer ${layer.level ?? index}`}
                  tone={summary.semantic_layers?.length ? 'rose' : 'orange'}
                />
              </div>
              <p className="text-[11px] text-gray-600 mt-2">{layer.body}</p>
              <p className="text-[11px] text-gray-500 mt-2">{(layer.ctes || []).join(', ')}</p>
              {typeof layer.confidence === 'number' && summary.semantic_layers?.length ? (
                <p className="text-[10px] text-gray-400 mt-2">Confidence {Math.round(layer.confidence * 100)}%</p>
              ) : null}
            </div>
          ))}
        </div>
      ) : null}
      {summary?.filter_notes?.length ? (
        <div className="rounded-xl border border-blue-100 bg-blue-50/40 p-3 mt-4">
          <p className="text-[10px] font-bold uppercase text-blue-700 mb-2">Filter and date propagation notes</p>
          {summary.filter_notes.map((item: string) => (
            <p key={item} className="text-[11px] text-blue-900">{item}</p>
          ))}
        </div>
      ) : null}
      {summary?.limitations?.length ? (
        <div className="rounded-xl border border-orange-100 bg-orange-50/40 p-3 mt-4">
          <p className="text-[10px] font-bold uppercase text-orange-700 mb-2">Interpretation limits</p>
          {(summary.limitations || []).map((item: string) => (
            <p key={item} className="text-[11px] text-orange-800">{item}</p>
          ))}
        </div>
      ) : null}
    </div>
  );
};

const CompactCompilerSummaryRow = ({
  value,
  modelUsed,
}: {
  value: any;
  modelUsed: string;
}) => (
  <div className="card">
    <div className="flex flex-wrap items-center gap-2">
      {(value?.chips || []).map((item: any) => (
        <div key={item.label} className="rounded-full border border-gray-200 bg-white px-3 py-1.5">
          <span className="text-[10px] font-bold uppercase text-gray-400">{item.label}</span>
          <span className="text-xs font-bold text-gray-800 ml-2">{item.value}</span>
        </div>
      ))}
      <div className="rounded-full border border-gray-200 bg-white px-3 py-1.5">
        <span className="text-[10px] font-bold uppercase text-gray-400">Model</span>
        <span className="text-xs font-bold text-gray-800 ml-2">{modelUsed || 'n/a'}</span>
      </div>
    </div>
    <p className="text-[11px] text-gray-700 mt-3">{value?.summary || 'No score explanation available.'}</p>
    {value?.explanations?.length ? (
      <div className="rounded-xl border border-gray-100 bg-gray-50/70 p-3 mt-3 space-y-1">
        {value.explanations.map((item: string) => (
          <p key={item} className="text-[11px] text-gray-500">{item}</p>
        ))}
      </div>
    ) : null}
  </div>
);

const ReviewQueueGuideCard = ({ summary }: { summary: any }) => {
  if (!summary || !Object.keys(summary).length) return null;
  return (
    <div className="card border-[#F3C9D1] bg-[#FFF0F3]/30">
      <h3 className="text-sm font-bold text-[#7F3143]">What this review stage is for</h3>
      <p className="text-[11px] text-[#9A3D50] mt-2">{summary.summary}</p>
      <div className="flex flex-wrap gap-2 mt-3">
        <ReviewStateChip label={`${summary.total_count || 0} total review items`} tone="rose" />
        <ReviewStateChip label={`${summary.visible_now_count || 0} shown first`} tone="orange" />
        <ReviewStateChip label={`${summary.follow_up_count || 0} follow-up items`} />
      </div>
      <div className="grid grid-cols-2 lg:grid-cols-5 gap-3 mt-4">
        {(summary.buckets || []).map((bucket: any) => (
          <div key={bucket.key} className="rounded-xl border border-[#F3C9D1] bg-white p-3">
            <p className="text-xl font-black text-[#B5485D]">{bucket.count}</p>
            <p className="text-[10px] font-bold uppercase text-gray-500 mt-1">{bucket.label}</p>
            <p className="text-[11px] text-gray-500 mt-2">{bucket.description}</p>
          </div>
        ))}
      </div>
      {(summary.sections_below || []).length ? (
        <div className="rounded-xl border border-[#F3C9D1] bg-white p-4 mt-4">
          <p className="text-[10px] font-bold uppercase text-gray-400 mb-3">Sections below on this screen</p>
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-3">
            {summary.sections_below.map((section: any) => (
              <div key={section.label} className="rounded-xl bg-[#FFF7FA] border border-[#F3C9D1] p-3">
                <div className="flex items-center justify-between gap-3">
                  <p className="text-xs font-bold text-gray-800">{section.label}</p>
                  <ReviewStateChip label={String(section.count ?? 0)} tone="rose" />
                </div>
                <p className="text-[11px] text-gray-600 mt-2">{section.description}</p>
              </div>
            ))}
          </div>
        </div>
      ) : null}
    </div>
  );
};

const PatchLayerCard = ({ patches }: { patches: any[] }) => {
  if (!patches.length) return null;
  return (
    <TextListCard
      title="Effective Patch Layer"
      tone="warning"
      items={patches.slice(0, 10).map((item: any) => ({
        key: item.review_key || item.key,
        title: item.review_key || item.key,
        meta: `${item.rule_type} | ${item.resolution_type} | ${item.scope}`,
        body: item.rule_type === 'dbx_optimization' ? '' : `Value: ${String(item.value || '').slice(0, 180)}`,
      }))}
    />
  );
};

const WorkflowPromptCard = ({
  title,
  body,
  actions,
}: {
  title: string;
  body: string;
  actions: Array<{ label: string; onClick: () => void; tone?: 'primary' | 'secondary'; disabled?: boolean }>;
}) => (
  <div className="card max-w-3xl mx-auto border-orange-200 bg-orange-50/20">
    <h3 className="text-base font-bold text-orange-800">{title}</h3>
    <p className="text-sm text-orange-700 mt-2">{body}</p>
    <div className="flex flex-wrap gap-3 mt-5">
      {actions.map((action) => (
        <button
          key={action.label}
          onClick={action.onClick}
          disabled={action.disabled}
          className={cn(
            action.tone === 'secondary'
              ? 'text-xs font-bold px-4 py-2 rounded-lg border border-orange-200 text-orange-700 bg-white hover:bg-orange-100'
              : 'btn-primary',
            action.disabled && 'opacity-50 cursor-not-allowed'
          )}
        >
          {action.label}
        </button>
      ))}
    </div>
  </div>
);

const RunTimelineCard = ({ items, title = 'Run Timeline' }: { items: any[]; title?: string }) => {
  if (!items?.length) return null;
  return (
    <div className="card border-[#E6D5C3] bg-[#FFF8F0]">
      <h3 className="text-sm font-bold text-gray-800 mb-4 flex items-center gap-2">
        <Activity className="w-4 h-4 text-[#B5485D]" /> {title}
      </h3>
      <div className="space-y-3">
        {items.map((item, index) => (
          <div key={`${item.stage}-${item.timestamp}-${index}`} className="flex items-start gap-3">
            <div className={cn(
              'mt-0.5 w-2.5 h-2.5 rounded-full',
              item.status === 'completed' ? 'bg-green-500' : item.status === 'running' ? 'bg-[#B5485D]' : item.status === 'warn' ? 'bg-orange-500' : item.status === 'error' ? 'bg-red-500' : 'bg-gray-300'
            )} />
            <div className="flex-1">
              <div className="flex items-center gap-2">
                <p className="text-xs font-bold text-gray-800">{formatLabel(item.stage || 'stage')}</p>
                <span className="text-[10px] uppercase font-bold text-gray-400">{item.status || 'info'}</span>
                <span className="text-[10px] text-gray-400">{toLocalTime(item.timestamp || '')}</span>
              </div>
              <p className="text-[11px] text-gray-600 mt-1">{item.message || ''}</p>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
};

const RunSummaryCard = ({ items, title }: { items: any[]; title: string }) => {
  if (!items?.length) return null;
  const summary = summarizeRunLog(items);
  return (
    <div className="card border-[#E6D5C3] bg-[#FFF8F0]">
      <div className="flex items-start justify-between gap-4">
        <div>
          <h3 className="text-sm font-bold text-gray-800">{title}</h3>
          <p className="text-[11px] text-gray-600 mt-1">{summary.finalMessage || 'Run completed.'}</p>
        </div>
        <div className="text-right">
          {summary.durationLabel && <p className="text-sm font-bold text-[#B5485D]">{summary.durationLabel}</p>}
          {summary.startedAt && <p className="text-[10px] text-gray-400 mt-1">Started {summary.startedAt}</p>}
        </div>
      </div>
    </div>
  );
};

const SourceSqlCard = ({ sql, filename }: { sql: string; filename: string }) => {
  if (!sql) return null;
  return (
    <div className="card">
      <div className="flex items-center justify-between gap-3 mb-3">
        <div>
          <h3 className="text-sm font-bold text-gray-800">Source SQL</h3>
          <p className="text-[11px] text-gray-500 mt-1">The input statement being analyzed and converted.</p>
        </div>
        <button onClick={() => downloadTextFile(filename, sql)} className="text-xs font-bold px-3 py-2 rounded-lg bg-white border border-gray-200 text-gray-700 hover:bg-gray-50 flex items-center gap-2">
          <Download className="w-3.5 h-3.5" /> Download Source
        </button>
      </div>
      <pre className="rounded-xl bg-gray-950 text-gray-50 p-5 overflow-auto min-h-[220px] max-h-[48vh] whitespace-pre-wrap text-[11px] leading-6 font-mono">
        {sql}
      </pre>
    </div>
  );
};

const RouteContextCard = ({ routeResolutions }: { routeResolutions: any[] }) => {
  if (!routeResolutions?.length) return null;
  const routeSourceLabel = (value: string) => {
    const normalized = String(value || '').toLowerCase();
    if (normalized.includes('published')) return { label: 'Published rule', tone: 'green' as const };
    if (normalized.includes('review_override')) return { label: 'Reviewed override', tone: 'rose' as const };
    if (normalized.includes('review')) return { label: 'Reviewed choice', tone: 'rose' as const };
    if (normalized.includes('govern')) return { label: 'Governed candidate', tone: 'orange' as const };
    return { label: value || 'Compiler default', tone: 'neutral' as const };
  };
  return (
    <div className="card border-[#F3C9D1] bg-[#FFF0F3]/30">
      <div className="flex items-start justify-between gap-4 mb-3">
        <div>
          <h3 className="text-sm font-bold text-[#7F3143]">Current Route Decisions</h3>
          <p className="text-[11px] text-[#9A3D50] mt-1">These are the routes the compiler is actively using right now. Route review is only needed when the source table has competing targets or the governed path is incomplete.</p>
        </div>
        <ReviewStateChip label={`${routeResolutions.length} active`} tone="rose" />
      </div>
      <div className="space-y-3">
        {routeResolutions.slice(0, 10).map((item: any) => {
          const source = routeSourceLabel(item.route_resolution || '');
          return (
            <div key={`${item.source_table}-${item.scope_name || 'scope'}`} className="rounded-xl border border-[#F3C9D1] bg-white p-4">
              <div className="flex items-start justify-between gap-3">
                <div>
                  <p className="text-[10px] font-bold uppercase text-gray-400">Source table</p>
                  <p className="text-sm font-bold text-gray-900 mt-1">{item.source_table || 'n/a'}</p>
                </div>
                <div className="flex flex-wrap gap-2 justify-end">
                  <ReviewStateChip label="Current active route" tone="rose" />
                  <ReviewStateChip label={source.label} tone={source.tone} />
                </div>
              </div>
              <div className="grid grid-cols-1 lg:grid-cols-[1.1fr,1fr,1fr] gap-3 mt-4">
                <div className="rounded-xl border border-gray-100 bg-gray-50/80 p-3">
                  <p className="text-[10px] font-bold uppercase text-gray-400">Active target</p>
                  <p className="text-[11px] text-gray-800 mt-1 break-all">{item.resolved_target || 'n/a'}</p>
                </div>
                <div className="rounded-xl border border-gray-100 bg-gray-50/80 p-3">
                  <p className="text-[10px] font-bold uppercase text-gray-400">Why this route is active</p>
                  <p className="text-[11px] text-gray-700 mt-1">{item.route_resolution || 'Compiler resolution'}</p>
                </div>
                <div className="rounded-xl border border-gray-100 bg-gray-50/80 p-3">
                  <p className="text-[10px] font-bold uppercase text-gray-400">Other referenced targets</p>
                  <p className="text-[11px] text-gray-700 mt-1">{item.required_targets?.length ? item.required_targets.slice(0, 4).join(', ') : 'None surfaced'}</p>
                </div>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
};

const QuerySummaryCard = ({ summary }: { summary: any }) => {
  if (!summary || !Object.keys(summary).length) return null;
  return (
    <div className="card border-[#F3C9D1] bg-[#FFF0F3]/40">
      <div className="flex items-start justify-between gap-4 mb-4">
        <div>
          <h3 className="text-sm font-bold text-[#7F3143]">Query Summary</h3>
          <p className="text-[11px] text-[#9A3D50] mt-1">{summary.headline || 'Query summary unavailable.'}</p>
        </div>
        <span className="text-[10px] font-bold uppercase px-2 py-0.5 rounded-full bg-white border border-[#F3C9D1] text-[#B5485D]">
          {summary.query_type || 'Query'}
        </span>
      </div>
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 mb-3">
        {[
          { label: 'Query Grain', value: summary.query_grain || 'n/a' },
          { label: 'Coverage', value: `${summary.coverage_pct ?? 0}%` },
          { label: 'CTEs', value: summary.cte_count ?? 0 },
          { label: 'Joins', value: summary.join_count ?? 0 },
        ].map((item) => (
          <div key={item.label} className="rounded-xl bg-white border border-[#F3C9D1] p-3">
            <p className="text-sm font-bold text-gray-800">{item.value}</p>
            <p className="text-[10px] uppercase font-bold text-gray-400 mt-1">{item.label}</p>
          </div>
        ))}
      </div>
      {summary.main_dependencies?.length > 0 && (
        <div className="mb-3">
          <p className="text-[10px] font-bold uppercase text-gray-400 mb-2">Main Dependencies</p>
          <div className="flex flex-wrap gap-2">
            {summary.main_dependencies.map((item: string) => (
              <span key={item} className="text-[10px] font-bold px-2 py-1 rounded-full bg-white border border-[#E6D5C3] text-gray-600">{item}</span>
            ))}
          </div>
        </div>
      )}
      {summary.known_risks?.length > 0 && (
        <div>
          <p className="text-[10px] font-bold uppercase text-gray-400 mb-2">Known Migration Risks</p>
          <div className="space-y-1">
            {summary.known_risks.map((item: string) => (
              <p key={item} className="text-[11px] text-gray-700">{item}</p>
            ))}
          </div>
        </div>
      )}
    </div>
  );
};

const downloadTextFile = (filename: string, content: string) => {
  const blob = new Blob([content], { type: 'text/plain;charset=utf-8' });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement('a');
  anchor.href = url;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  document.body.removeChild(anchor);
  URL.revokeObjectURL(url);
};

const CodePane = ({ title, code, filename }: { title: string; code: string; filename: string }) => (
  <div className="card border-green-200 bg-green-50/20">
    <div className="flex items-center justify-between gap-3 mb-3">
      <div>
        <h3 className="text-sm font-bold text-green-800">{title}</h3>
        <p className="text-[11px] text-green-700 mt-1">Formatted Databricks SQL output.</p>
      </div>
      <button onClick={() => downloadTextFile(filename, code || '')} className="text-xs font-bold px-3 py-2 rounded-lg bg-white border border-green-200 text-green-700 hover:bg-green-100 flex items-center gap-2">
        <Download className="w-3.5 h-3.5" /> Download SQL
      </button>
    </div>
    <pre className="rounded-xl bg-[#10231B] text-green-50 p-5 overflow-auto min-h-[420px] max-h-[72vh] whitespace-pre-wrap text-[11px] leading-6 font-mono">
      {code || '-- No converted SQL available'}
    </pre>
  </div>
);

const MappingTraceCard = ({ items }: { items: any[] }) => {
  if (!items?.length) return null;
  return (
    <div className="card">
      <h3 className="text-sm font-bold text-gray-800 mb-3 flex items-center gap-2">
        <ArrowLeftRight className="w-4 h-4 text-[#B5485D]" /> How This Was Converted
      </h3>
      <div className="space-y-3">
        {items.slice(0, 12).map((item: any) => (
          <div key={item.id} className="rounded-xl border border-gray-100 bg-white p-3">
            <div className="flex items-start justify-between gap-4">
              <div className="flex-1">
                <p className="text-xs font-bold text-gray-800">{item.rule}</p>
                <p className="text-[11px] text-gray-500 mt-1">Source</p>
                <p className="text-[11px] text-gray-700 font-mono">{item.source}</p>
                <p className="text-[11px] text-gray-500 mt-2">Target</p>
                <p className="text-[11px] text-gray-700 font-mono">{item.target}</p>
                {item.evidence?.length > 0 && <p className="text-[11px] text-gray-500 mt-2">Evidence: {item.evidence.join(', ')}</p>}
                {item.review_affected && <p className="text-[11px] text-[#B5485D] mt-2">Affected by a reviewed decision or persisted patch.</p>}
              </div>
              <div className="text-right">
                <span className={cn('text-[10px] font-bold uppercase px-2 py-0.5 rounded-full', item.deterministic ? 'bg-green-100 text-green-700' : 'bg-blue-100 text-blue-700')}>
                  {item.deterministic ? 'deterministic' : 'assisted'}
                </span>
                <p className="text-[10px] text-gray-400 mt-2">Confidence {Math.round((item.confidence || 0) * 100)}%</p>
              </div>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
};

const ConversionWalkthroughCard = ({ value }: { value: any }) => {
  if (!value || !Object.keys(value).length) return null;
  const routeItems = value.route_items || [];
  const traceRows = value.trace_rows || [];
  const compilerChanges = value.compiler_changes || [];
  const attentionPoints = value.attention_points || [];
  return (
    <div className="card border-[#E6D5C3] bg-[#FFF8F0]">
      <div className="flex items-start justify-between gap-4 mb-4">
        <div>
          <h3 className="text-sm font-bold text-gray-800 flex items-center gap-2">
            <ArrowLeftRight className="w-4 h-4 text-[#B5485D]" /> {value.headline || 'Conversion walkthrough'}
          </h3>
          <p className="text-[11px] text-gray-600 mt-1">{value.summary || 'No conversion summary available.'}</p>
          {value.validation_note ? <p className="text-[11px] text-[#B5485D] mt-2">{value.validation_note}</p> : null}
        </div>
        <span className="text-[10px] font-bold uppercase px-2 py-0.5 rounded-full bg-white border border-[#E6D5C3] text-[#B5485D]">
          {value.auto_applied_count || 0} first-pass decisions
        </span>
      </div>

      {routeItems.length > 0 && (
        <div className="mb-5">
          <p className="text-[10px] font-bold uppercase text-gray-400 mb-2">Table And Route Decisions</p>
          <div className="overflow-auto rounded-xl border border-gray-100 bg-white">
            <table className="min-w-full text-left text-[11px]">
              <thead className="bg-gray-50">
                <tr>
                  <th className="px-4 py-3 font-bold uppercase text-gray-500">Source Table</th>
                  <th className="px-4 py-3 font-bold uppercase text-gray-500">Active Route</th>
                  <th className="px-4 py-3 font-bold uppercase text-gray-500">Why</th>
                  <th className="px-4 py-3 font-bold uppercase text-gray-500">Also Referenced</th>
                </tr>
              </thead>
              <tbody>
                {routeItems.map((item: any, index: number) => (
                  <tr key={`${item.source_table}-${item.target_table}-${index}`} className="border-t border-gray-100 align-top">
                    <td className="px-4 py-3 font-bold text-gray-800">{item.source_table}</td>
                    <td className="px-4 py-3 text-gray-700">{item.target_table}</td>
                    <td className="px-4 py-3 text-gray-600">{item.why}</td>
                    <td className="px-4 py-3 text-gray-500">{(item.also_referenced || []).length ? item.also_referenced.join(', ') : 'None surfaced'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {traceRows.length > 0 && (
        <div className="mb-5">
          <p className="text-[10px] font-bold uppercase text-gray-400 mb-2">Main Source-To-Target Mappings</p>
          <div className="overflow-auto rounded-xl border border-gray-100 bg-white">
            <table className="min-w-full text-left text-[11px]">
              <thead className="bg-gray-50">
                <tr>
                  <th className="px-4 py-3 font-bold text-gray-500 uppercase">Source</th>
                  <th className="px-4 py-3 font-bold text-gray-500 uppercase">Converted To</th>
                  <th className="px-4 py-3 font-bold text-gray-500 uppercase">Why</th>
                  <th className="px-4 py-3 font-bold text-gray-500 uppercase">Review</th>
                </tr>
              </thead>
              <tbody>
                {traceRows.map((item: any, index: number) => (
                  <tr key={`${item.source}-${index}`} className="border-t border-gray-100 align-top">
                    <td className="px-4 py-3 font-mono text-gray-700 whitespace-pre-wrap">{item.source}</td>
                    <td className="px-4 py-3 font-mono text-gray-700 whitespace-pre-wrap">{item.target}</td>
                    <td className="px-4 py-3 text-gray-600">
                      <p className="font-bold text-gray-700 mb-1">{item.rule}</p>
                      <p>{item.why}</p>
                      {item.confidence ? <p className="text-[10px] text-gray-400 mt-2">Confidence {item.confidence}%</p> : null}
                    </td>
                    <td className="px-4 py-3 text-gray-600">{item.review_affected ? 'Reviewed or patch-driven' : 'Compiler only'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {(compilerChanges.length > 0 || attentionPoints.length > 0) && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          <div className="rounded-xl border border-gray-100 bg-white p-4">
            <p className="text-[10px] font-bold uppercase text-gray-400 mb-2">Major Compiler Changes</p>
            <div className="flex flex-wrap gap-2">
              {compilerChanges.map((item: any) => (
                <span key={item.label} className="text-[10px] font-bold px-2 py-1 rounded-full bg-[#FFF0F3] border border-[#F3C9D1] text-[#B5485D]">
                  {item.label}: {item.count}
                </span>
              ))}
            </div>
          </div>
          <div className="rounded-xl border border-gray-100 bg-white p-4">
            <p className="text-[10px] font-bold uppercase text-gray-400 mb-2">Still Needs Attention</p>
            {attentionPoints.length ? (
              <div className="space-y-2">
                {attentionPoints.map((item: any, index: number) => (
                  <div key={`${item.title}-${index}`}>
                    <p className="text-xs font-bold text-gray-800">{item.title}</p>
                    <p className="text-[11px] text-gray-600 mt-1">{item.body}</p>
                  </div>
                ))}
              </div>
            ) : (
              <p className="text-[11px] text-gray-500">No remaining attention points were surfaced for this run.</p>
            )}
          </div>
        </div>
      )}
    </div>
  );
};

const AutoAppliedMappingsCard = ({ items }: { items: any[] }) => {
  if (!items?.length) return null;
  return (
    <div className="card border-green-200 bg-green-50/20">
      <div className="flex items-start justify-between gap-4 mb-3">
        <div>
          <h3 className="text-sm font-bold text-green-800">First-Pass Straight Mappings</h3>
          <p className="text-[11px] text-green-700 mt-1">
            These file-scoped mappings were auto-applied because the compiler already had a clear override path and the recommendation met the safety threshold.
          </p>
        </div>
        <span className="rounded-full bg-green-100 text-green-700 text-[10px] font-bold uppercase px-2 py-1">
          {items.length} applied
        </span>
      </div>
      <div className="space-y-3">
        {items.slice(0, 8).map((item: any) => (
          <div key={`${item.review_key}-${item.override_key}`} className="rounded-xl border border-green-100 bg-white p-4">
            <div className="flex items-start justify-between gap-3">
              <div>
                <p className="text-xs font-bold text-gray-800">{item.label || item.override_value}</p>
                <p className="text-[11px] text-gray-500 mt-1">{formatLabel(item.recommendation_type || 'mapping')}</p>
              </div>
              <span className="text-[10px] font-bold uppercase rounded-full bg-gray-100 text-gray-600 px-2 py-1">
                {Math.round((item.confidence || 0) * 100)}%
              </span>
            </div>
            <p className="text-xs text-gray-700 mt-3 font-mono break-all">
              {item.override_key} =&gt; {item.override_value}
            </p>
            {item.why ? <p className="text-[11px] text-gray-600 mt-2">{item.why}</p> : null}
          </div>
        ))}
      </div>
    </div>
  );
};

const MarkdownCard = ({ title, markdown }: { title: string; markdown: string }) => {
  if (!markdown) return null;
  const lines = markdown.split('\n');
  return (
    <div className="card">
      <h3 className="text-sm font-bold text-gray-800 mb-4 flex items-center gap-2">
        <FileText className="w-4 h-4 text-[#B5485D]" /> {title}
      </h3>
      <div className="space-y-2">
        {lines.map((line, index) => {
          const trimmed = line.trim();
          if (!trimmed) return <div key={index} className="h-2" />;
          if (trimmed.startsWith('- ')) return <p key={index} className="text-[12px] text-gray-700 pl-4">- {trimmed.slice(2)}</p>;
          if (trimmed.startsWith('  - ')) return <p key={index} className="text-[12px] text-gray-600 pl-8">- {trimmed.slice(4)}</p>;
          if (trimmed.startsWith('### ')) return <h4 key={index} className="text-sm font-bold text-gray-800 mt-3">{trimmed.slice(4)}</h4>;
          if (trimmed.startsWith('## ')) return <h3 key={index} className="text-base font-bold text-gray-900 mt-4">{trimmed.slice(3)}</h3>;
          if (trimmed.startsWith('# ')) return <h2 key={index} className="text-lg font-black text-gray-900">{trimmed.slice(2)}</h2>;
          if (trimmed.startsWith('- ')) return <p key={index} className="text-[12px] text-gray-700 pl-4">• {trimmed.slice(2)}</p>;
          if (trimmed.startsWith('  - ')) return <p key={index} className="text-[12px] text-gray-600 pl-8">◦ {trimmed.slice(4)}</p>;
          return <p key={index} className="text-[12px] text-gray-700 whitespace-pre-wrap">{trimmed}</p>;
        })}
      </div>
    </div>
  );
};

const ValidationSummaryCard = ({ summary }: { summary: any }) => {
  if (!summary || !Object.keys(summary).length) return null;
  return (
    <div className={cn('card', summary.verdict === 'PASS' ? 'border-green-200 bg-green-50/20' : 'border-orange-200 bg-orange-50/20')}>
      <div className="flex items-start justify-between gap-4 mb-3">
        <div>
          <h3 className="text-sm font-bold text-gray-800">Validation Summary</h3>
          <p className="text-[11px] text-gray-600 mt-1">{summary.headline || summary.suggested_next_action || 'No summary available.'}</p>
        </div>
        <span className={cn('text-[10px] font-bold uppercase px-2 py-0.5 rounded-full', summary.verdict === 'PASS' ? 'bg-green-100 text-green-700' : 'bg-orange-100 text-orange-700')}>
          {summary.verdict || 'UNKNOWN'}
        </span>
      </div>
      {summary.business_summary && <p className="text-xs text-gray-700 mb-3">{summary.business_summary}</p>}
      {summary.likely_root_cause && <p className="text-xs text-gray-700 mb-3"><span className="font-bold">Likely root cause:</span> {summary.likely_root_cause}</p>}
      {summary.failed_checks?.length > 0 && (
        <div className="space-y-2 mb-3">
          {summary.failed_checks.map((item: any) => (
            <div key={item.name} className="rounded-xl border border-orange-100 bg-white p-3">
              <p className="text-xs font-bold text-gray-800">{item.name}</p>
              <p className="text-[11px] text-gray-500 mt-1">Legacy: {item.legacy} | Converted: {item.converted}</p>
            </div>
          ))}
        </div>
      )}
      {(summary.impacted_rules?.length > 0 || summary.impacted_sql_spans?.length > 0) && (
        <div className="grid grid-cols-2 gap-3">
          <div className="rounded-xl bg-white border border-gray-100 p-3">
            <p className="text-[10px] font-bold uppercase text-gray-400 mb-2">Impacted Rules</p>
            {(summary.impacted_rules || []).map((item: string) => <p key={item} className="text-[11px] text-gray-700">{item}</p>)}
          </div>
          <div className="rounded-xl bg-white border border-gray-100 p-3">
            <p className="text-[10px] font-bold uppercase text-gray-400 mb-2">Impacted SQL Spans</p>
            {(summary.impacted_sql_spans || []).map((item: string) => <p key={item} className="text-[11px] text-gray-700">{item}</p>)}
          </div>
        </div>
      )}
      <details className="mt-4 rounded-xl border border-gray-100 bg-white p-3">
        <summary className="text-[11px] font-bold text-gray-700 cursor-pointer">Developer details</summary>
        <div className="mt-3 space-y-2">
          {summary.failed_checks?.length > 0 && (
            <div>
              <p className="text-[10px] font-bold uppercase text-gray-400 mb-2">Detailed failing checks</p>
              {summary.failed_checks.map((item: any) => (
                <p key={`detail-${item.name}`} className="text-[11px] text-gray-600">{item.name}: DDM {item.legacy} | USDH {item.converted}</p>
              ))}
            </div>
          )}
          {summary.developer_details?.first_failing_slice && <p className="text-[11px] text-gray-600">First failing slice: {summary.developer_details.first_failing_slice}</p>}
          {summary.developer_details?.recommended_fix_type && <p className="text-[11px] text-gray-600">Suggested fix type: {summary.developer_details.recommended_fix_type}</p>}
        </div>
      </details>
    </div>
  );
};

const ValidationGateCard = ({ summary }: { summary: any }) => {
  if (!summary || !Object.keys(summary).length) return null;
  const breakdown = summary.score_breakdown || {};
  return (
    <div className={cn('card h-full', summary.verdict === 'PASS' ? 'border-green-200 bg-green-50/20' : 'border-orange-200 bg-orange-50/20')}>
      <div className="flex items-start justify-between gap-4 mb-3">
        <div>
          <h3 className="text-sm font-bold text-gray-800">Validation Gate</h3>
          <p className="text-[11px] text-gray-600 mt-1">{summary.summary || 'No validation gate summary available.'}</p>
        </div>
        <ReviewStateChip label={summary.verdict || 'UNKNOWN'} tone={summary.verdict === 'PASS' ? 'green' : 'orange'} />
      </div>
      <div className="grid grid-cols-2 gap-3 mb-4">
        {[
          { label: 'Review readiness', value: breakdown.review_readiness ?? 0 },
          { label: 'Synthetic execution', value: breakdown.synthetic_execution ?? 0 },
          { label: 'Blocking gaps', value: breakdown.blocking_gap_count ?? 0 },
          { label: 'Conflicts now', value: summary.linked_conflict_count ?? 0 },
        ].map((item) => (
          <div key={item.label} className="rounded-xl border border-gray-100 bg-white p-3">
            <p className="text-lg font-black text-gray-900">{item.value}</p>
            <p className="text-[10px] font-bold uppercase text-gray-400 mt-1">{item.label}</p>
          </div>
        ))}
      </div>
      {summary.business_summary ? <p className="text-xs text-gray-700 mb-3">{summary.business_summary}</p> : null}
      {summary.failed_checks?.length > 0 ? (
        <div className="rounded-xl border border-orange-100 bg-white p-3 mb-3">
          <p className="text-[10px] font-bold uppercase text-orange-700 mb-2">Failed checks</p>
          <div className="space-y-2">
            {summary.failed_checks.slice(0, 5).map((item: any) => (
              <div key={item.name}>
                <p className="text-xs font-bold text-gray-800">{item.name}</p>
                <p className="text-[11px] text-gray-500 mt-1">Legacy: {item.legacy} | Converted: {item.converted}</p>
              </div>
            ))}
          </div>
        </div>
      ) : null}
      {summary.linked_conflicts_preview?.length > 0 ? (
        <div className="rounded-xl border border-gray-100 bg-white p-3 mb-3">
          <p className="text-[10px] font-bold uppercase text-gray-400 mb-2">Conflicts linked to the failed checks</p>
          <div className="space-y-2">
            {summary.linked_conflicts_preview.map((item: any) => (
              <div key={item.review_key}>
                <p className="text-xs font-bold text-gray-800">{item.title || item.review_key}</p>
                <p className="text-[11px] text-gray-600 mt-1">{item.why_now || item.summary}</p>
              </div>
            ))}
          </div>
        </div>
      ) : null}
      {summary.suggested_next_action ? (
        <div className="rounded-xl border border-gray-100 bg-white p-3">
          <p className="text-[10px] font-bold uppercase text-gray-400 mb-1">Suggested next action</p>
          <p className="text-[11px] text-gray-700">{summary.suggested_next_action}</p>
          {summary.likely_root_cause ? <p className="text-[11px] text-gray-500 mt-2">Likely root cause: {summary.likely_root_cause}</p> : null}
        </div>
      ) : null}
    </div>
  );
};

const TraceabilityReportCard = ({ value, rationalizationMarkdown }: { value: any; rationalizationMarkdown?: string }) => {
  if (!value || !Object.keys(value).length) return null;
  const lineage = value.cte_lineage || {};
  return (
    <div className="card border-[#E6D5C3] bg-[#FFF8F0]">
      <div className="flex items-start justify-between gap-4 mb-4">
        <div>
          <h3 className="text-sm font-bold text-gray-800">Traceability Report</h3>
          <p className="text-[11px] text-gray-600 mt-1">{value.summary || 'No traceability summary available.'}</p>
        </div>
        <div className="flex flex-wrap gap-2 justify-end">
          <ReviewStateChip label={`${(value.main_mappings || []).length} mappings`} tone="rose" />
          <ReviewStateChip label={`${(value.route_items || []).length} routes`} tone="orange" />
          <ReviewStateChip label={`${(value.key_joins || []).length} joins/lookups`} tone="blue" />
        </div>
      </div>

      {(value.main_mappings || []).length > 0 ? (
        <div className="mb-4">
          <p className="text-[10px] font-bold uppercase text-gray-400 mb-2">Main source-to-target mappings</p>
          <div className="overflow-auto rounded-xl border border-gray-100 bg-white">
            <table className="min-w-full text-left text-[11px]">
              <thead className="bg-gray-50">
                <tr>
                  <th className="px-4 py-3 font-bold text-gray-500 uppercase">Source</th>
                  <th className="px-4 py-3 font-bold text-gray-500 uppercase">Converted to</th>
                  <th className="px-4 py-3 font-bold text-gray-500 uppercase">Why</th>
                </tr>
              </thead>
              <tbody>
                {(value.main_mappings || []).map((item: any, index: number) => (
                  <tr key={`${item.source}-${index}`} className="border-t border-gray-100 align-top">
                    <td className="px-4 py-3 font-mono text-gray-700 whitespace-pre-wrap">{item.source}</td>
                    <td className="px-4 py-3 font-mono text-gray-700 whitespace-pre-wrap">{item.target}</td>
                    <td className="px-4 py-3 text-gray-600">
                      <p className="font-bold text-gray-700 mb-1">{item.rule}</p>
                      <p>{item.why}</p>
                      {item.review_affected ? <p className="text-[10px] text-[#B5485D] mt-2">Affected by reviewed or persisted decisions.</p> : null}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      ) : null}

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="rounded-xl border border-gray-100 bg-white p-4">
          <p className="text-[10px] font-bold uppercase text-gray-400 mb-2">Active route decisions</p>
          {(value.route_items || []).length ? (
            <div className="space-y-2">
              {(value.route_items || []).map((item: any, index: number) => (
                <div key={`${item.source_table}-${index}`}>
                  <p className="text-xs font-bold text-gray-800">{item.source_table}</p>
                  <p className="text-[11px] text-gray-700 mt-1">{item.target_table}</p>
                  <p className="text-[11px] text-gray-500 mt-1">{item.why}</p>
                </div>
              ))}
            </div>
          ) : (
            <p className="text-[11px] text-gray-500">No explicit route decisions were surfaced for this file.</p>
          )}
        </div>
        <div className="rounded-xl border border-gray-100 bg-white p-4">
          <p className="text-[10px] font-bold uppercase text-gray-400 mb-2">Key joins, history, lookups, and splits</p>
          {(value.key_joins || []).length ? (
            <div className="space-y-2">
              {(value.key_joins || []).map((item: any, index: number) => (
                <div key={`${item.source}-${index}`}>
                  <p className="text-xs font-bold text-gray-800">{item.rule}</p>
                  <p className="text-[11px] text-gray-700 mt-1 font-mono break-all">{item.source}</p>
                  <p className="text-[11px] text-gray-500 mt-1">{item.target}</p>
                </div>
              ))}
            </div>
          ) : (
            <p className="text-[11px] text-gray-500">No major join or lookup rewrites were highlighted.</p>
          )}
        </div>
      </div>

      {(value.auto_applied_decisions || []).length > 0 ? (
        <div className="rounded-xl border border-green-100 bg-green-50/40 p-4 mt-4">
          <p className="text-[10px] font-bold uppercase text-green-700 mb-2">First-pass auto-applied decisions</p>
          <div className="space-y-2">
            {(value.auto_applied_decisions || []).map((item: any, index: number) => (
              <div key={`${item.override_key}-${index}`}>
                <p className="text-xs font-bold text-gray-800">{item.label || item.override_value || item.override_key}</p>
                <p className="text-[11px] text-gray-600 mt-1">{item.override_key ? `${item.override_key} -> ${item.override_value}` : item.why}</p>
              </div>
            ))}
          </div>
        </div>
      ) : null}

      <details className="rounded-xl border border-gray-100 bg-white p-4 mt-4">
        <summary className="text-[11px] font-bold text-gray-700 cursor-pointer">CTE lineage and narrative</summary>
        <div className="mt-4 space-y-4">
          {lineage?.ctes?.length ? <CteDependencyGraphCard ctes={lineage.ctes} summary={lineage} /> : null}
          {rationalizationMarkdown ? <MarkdownCard title="Full narrative" markdown={rationalizationMarkdown} /> : null}
        </div>
      </details>
    </div>
  );
};

const ActionPreviewCard = ({ items }: { items: Array<{ key: string; title: string; body: string; meta: string }> }) => {
  if (!items.length) return null;
  return (
    <div className="card border-[#F3C9D1] bg-[#FFF0F3]/30">
      <h3 className="text-sm font-bold text-[#7F3143] mb-3">Staged Action Preview</h3>
      <div className="space-y-3">
        {items.map((item) => (
          <div key={item.key} className="rounded-xl border border-[#F3C9D1] bg-white p-3">
            <p className="text-xs font-bold text-gray-800">{item.title}</p>
            <p className="text-[11px] text-gray-500 mt-1">{item.meta}</p>
            <p className="text-[11px] text-gray-700 mt-2">{item.body}</p>
          </div>
        ))}
      </div>
    </div>
  );
};

const ReviewStateChip = ({
  label,
  tone = 'neutral',
}: {
  label: string;
  tone?: 'neutral' | 'rose' | 'orange' | 'green' | 'blue';
}) => {
  const toneClass =
    tone === 'rose'
      ? 'bg-[#FFF0F3] border-[#F3C9D1] text-[#B5485D]'
      : tone === 'orange'
        ? 'bg-orange-50 border-orange-200 text-orange-700'
        : tone === 'green'
          ? 'bg-green-50 border-green-200 text-green-700'
          : tone === 'blue'
            ? 'bg-blue-50 border-blue-200 text-blue-700'
            : 'bg-gray-50 border-gray-200 text-gray-600';
  return <span className={cn('text-[10px] font-bold uppercase px-2 py-1 rounded-full border', toneClass)}>{label}</span>;
};

const ChoiceChip = ({
  label,
  description,
  active = false,
  recommended = false,
  onClick,
  tone = 'rose',
  disabled = false,
}: {
  label: string;
  description?: string;
  active?: boolean;
  recommended?: boolean;
  onClick: () => void;
  tone?: 'rose' | 'orange' | 'green' | 'gray';
  disabled?: boolean;
}) => {
  const toneClass =
    tone === 'orange'
      ? active
        ? 'bg-orange-600 border-orange-600 text-white'
        : 'bg-white border-orange-200 text-orange-700 hover:bg-orange-50'
      : tone === 'green'
        ? active
          ? 'bg-green-600 border-green-600 text-white'
          : 'bg-white border-green-200 text-green-700 hover:bg-green-50'
        : tone === 'gray'
          ? active
            ? 'bg-gray-700 border-gray-700 text-white'
            : 'bg-white border-gray-200 text-gray-700 hover:bg-gray-50'
          : active
            ? 'bg-[#B5485D] border-[#B5485D] text-white'
            : 'bg-white border-[#F3C9D1] text-[#B5485D] hover:bg-[#FFF0F3]';

  return (
    <button
      type="button"
      onClick={onClick}
      disabled={disabled}
      className={cn(
        'rounded-xl border px-3 py-2 text-left transition-colors min-w-[180px]',
        toneClass,
        disabled && 'opacity-50 cursor-not-allowed'
      )}
    >
      <div className="flex items-center gap-2">
        <span
          className={cn(
            'w-3.5 h-3.5 rounded-full border flex-shrink-0',
            active ? 'border-white bg-white/80' : 'border-current bg-transparent'
          )}
        >
          {active ? <span className="block w-1.5 h-1.5 rounded-full bg-current mx-auto mt-[4px]" /> : null}
        </span>
        <span className="text-[11px] font-bold">{label}</span>
        {recommended ? <span className="text-[9px] font-bold uppercase opacity-80">recommended</span> : null}
      </div>
      {description ? <p className="text-[10px] mt-1 opacity-90">{description}</p> : null}
    </button>
  );
};

const ReusableDecisionComparisonCard = ({
  item,
  variant,
  onDecision,
  selectedAction,
}: {
  item: any;
  variant: 'rule' | 'optimization';
  onDecision: (decisionId: string, action: 'publish' | 'reject') => void;
  selectedAction?: 'publish' | 'reject' | null;
}) => {
  const isOptimization = variant === 'optimization';
  const title = isOptimization ? 'Reusable tuning note candidate' : 'Reusable rule candidate';
  const publishLabel = isOptimization ? 'Publish reusable note' : 'Publish reusable rule';
  const rejectLabel = isOptimization ? 'Keep local note only' : 'Keep local decision only';
  const currentDecision = item.recommendation_label || item.reviewer_notes || 'A file-scoped reviewed decision is already in effect for this run.';
  const mappingValue =
    item.override_key && item.override_value
      ? `${item.override_key} -> ${item.override_value}`
      : item.override_value || item.override_key || '';

  return (
    <div className={cn('rounded-2xl border bg-white p-4', isOptimization ? 'border-blue-100' : 'border-orange-100')}>
      <div className="grid grid-cols-1 xl:grid-cols-[220px,1fr,1fr,260px] gap-3 items-start">
        <div>
          <p className="text-xs font-bold text-gray-900">{item.review_key}</p>
          <p className="text-[11px] text-gray-500 mt-1">{title}</p>
          <div className="flex flex-wrap gap-2 mt-2">
            <ReviewStateChip label={item.source || 'reviewed'} tone={isOptimization ? 'blue' : 'orange'} />
            <ReviewStateChip label={item.active_scope || 'global candidate'} />
            <ReviewStateChip label={item.status || 'pending approval'} tone="rose" />
            {selectedAction ? (
              <ReviewStateChip
                label={selectedAction === 'publish' ? 'selected: publish' : 'selected: keep local'}
                tone={selectedAction === 'publish' ? 'green' : 'neutral'}
              />
            ) : null}
          </div>
        </div>
        <div className="rounded-xl border border-gray-100 bg-gray-50/80 p-3">
          <p className="text-[10px] font-bold uppercase text-gray-400 mb-2">Current file decision</p>
          <p className="text-[11px] text-gray-700">{currentDecision}</p>
          {mappingValue ? <p className="text-[11px] font-mono text-gray-700 mt-2 break-all">{mappingValue}</p> : null}
        </div>
        <div className={cn('rounded-xl border p-3', isOptimization ? 'border-blue-100 bg-blue-50/50' : 'border-orange-100 bg-orange-50/40')}>
          <p className="text-[10px] font-bold uppercase text-gray-400 mb-2">Reusable outcome</p>
          <p className="text-[11px] text-gray-600">
            {isOptimization
              ? 'Publish only if this tuning guidance should stay visible for similar future SQL patterns.'
              : 'Publish only if the same route, mapping, or unsupported-field decision should become reusable compiler knowledge.'}
          </p>
        </div>
        <div className="flex flex-col gap-2">
          <ChoiceChip
            label={publishLabel}
            description="Stage this for reusable publication. Nothing executes until you apply reusable decisions."
            active={selectedAction === 'publish'}
            onClick={() => onDecision(item.decision_id, 'publish')}
            tone="green"
          />
          <ChoiceChip
            label={rejectLabel}
            description="Stage this to remain local only. Nothing executes until you apply reusable decisions."
            active={selectedAction === 'reject'}
            onClick={() => onDecision(item.decision_id, 'reject')}
            tone="gray"
          />
        </div>
      </div>
    </div>
  );
};

export const MigrationWorkspace = () => {
  const [phase, setPhase] = useState<Phase>('upload');
  const [files, setFiles] = useState<FileEntry[]>([]);
  const [selectedFile, setSelectedFile] = useState<string | null>(null);
  const [kbStats, setKbStats] = useState<any>(null);
  const [sampleFiles, setSampleFiles] = useState<string[]>([]);
  const [discovery, setDiscovery] = useState<any>(null);
  const [conversion, setConversion] = useState<any>(null);
  const [testResult, setTestResult] = useState<any>(null);
  const [report, setReport] = useState<Report | null>(null);
  const [overrideDrafts, setOverrideDrafts] = useState<Record<string, string>>({});
  const [decisionDrafts, setDecisionDrafts] = useState<Record<string, any>>({});
  const [reviewDecisions, setReviewDecisions] = useState<any[]>([]);
  const [loading, setLoading] = useState(false);
  const [settings, setSettings] = useState<any>(null);
  const [activeRunLog, setActiveRunLog] = useState<any[]>([]);
  const [governanceActionState, setGovernanceActionState] = useState<Record<string, 'publish' | 'reject'>>({});
  const contentRef = useRef<HTMLDivElement | null>(null);

  function buildDecisionDrafts(decisions: any[]) {
    return Object.fromEntries(
      (decisions || []).map((decision: any) => [
        decision.review_key,
        {
          decision_id: decision.decision_id,
          review_type: decision.review_type,
          status: decision.status || 'accepted',
          resolution_type: decision.resolution_type || 'runtime_override',
          override_key: decision.override_key || '',
          override_value: decision.override_value || '',
          recommendation_label: decision.recommendation_label || '',
          reviewer_notes: decision.reviewer_notes || '',
          promote_to_kb: decision.status === 'promoted_to_kb' || decision.scope === 'global',
          scope: decision.scope || 'file',
        },
      ])
    );
  }

  const hydrateReviewArtifacts = (payload: any) => {
    const decisions = payload?.review_decisions || [];
    setReviewDecisions(decisions);
    setOverrideDrafts(payload?.effective_overrides || payload?.active_overrides || {});
    setDecisionDrafts(buildDecisionDrafts(decisions));
    setGovernanceActionState({});
  };

  const applyCombinedConversionResponse = (response: any, nextPhase: Phase = 'convert') => {
    const result = response?.result || null;
    const test = response?.test || null;
    setConversion(result);
    if (result) {
      hydrateReviewArtifacts(result);
    }
    setTestResult(test || null);
    setReport(response?.report || null);
    setPhase(nextPhase);
    setActiveRunLog(test?.run_log || result?.run_log || []);
  };

  const startRunLog = (stage: 'discovery' | 'conversion' | 'review' | 'validation', messages: string[]) => {
    const timestamp = new Date().toLocaleTimeString();
    setActiveRunLog(
      messages.map((message, index) => ({
        stage,
        status: index === 0 ? 'running' : 'info',
        message,
        timestamp,
      }))
    );
  };

  const materializeDecision = (reviewKey: string, draft: any, reviewItem: any) => {
    const overrideKey = draft.override_key || reviewItem?.override_key || '';
    const overrideValue = overrideKey ? (overrideDrafts[overrideKey] || draft.override_value || '') : (draft.override_value || '');
    return {
      decision_id: draft.decision_id,
      review_key: reviewKey,
      review_type: draft.review_type || reviewItem?.review_type || 'gap',
      status: draft.status || 'accepted',
      resolution_type: draft.resolution_type || 'runtime_override',
      override_key: overrideKey,
      override_value: overrideValue,
      recommendation_label: draft.recommendation_label || '',
      reviewer_notes: draft.reviewer_notes || '',
      promote_to_kb: !!draft.promote_to_kb,
      scope: draft.promote_to_kb ? 'global' : 'file',
    };
  };

  const shouldPersistDecision = (decision: any) => {
    if (decision.status === 'rejected') return true;
    if (decision.promote_to_kb) return true;
    if (decision.reviewer_notes) return true;
    if (decision.override_key && decision.override_value) return true;
    return decision.resolution_type && decision.resolution_type !== 'runtime_override';
  };

  const comparableDecision = (decision: any) =>
    JSON.stringify({
      review_type: decision.review_type || 'gap',
      status: decision.status || 'accepted',
      resolution_type: decision.resolution_type || 'runtime_override',
      override_key: decision.override_key || '',
      override_value: decision.override_value || '',
      recommendation_label: decision.recommendation_label || '',
      reviewer_notes: decision.reviewer_notes || '',
      promote_to_kb: !!decision.promote_to_kb,
      scope: decision.scope || (decision.promote_to_kb ? 'global' : 'file'),
    });

  useEffect(() => {
    api('/api/kb/stats').then((r) => setKbStats(r.stats));
    api('/api/settings').then((r) => setSettings(r));
    api('/api/sample-files').then((r) => setSampleFiles(r.files || []));
    refreshFiles();
  }, []);

  useEffect(() => {
    setOverrideDrafts({});
    setDecisionDrafts({});
    setReviewDecisions([]);
    setGovernanceActionState({});
    setDiscovery(null);
    setConversion(null);
    setTestResult(null);
    setReport(null);
    if (!selectedFile) return;
    api(`/api/reviews/${encodeURIComponent(selectedFile)}`)
      .then((response) => {
        setReviewDecisions(response.decisions || []);
        setOverrideDrafts(response.effective_overrides || {});
        setDecisionDrafts(buildDecisionDrafts(response.decisions || []));
      })
      .catch(() => undefined);
  }, [selectedFile]);

  useEffect(() => {
    contentRef.current?.scrollTo({ top: 0, behavior: 'smooth' });
  }, [phase]);

  const refreshFiles = async () => {
    const response = await api('/api/files');
    setFiles(response.files || []);
  };

  const handleUpload = async (event: React.ChangeEvent<HTMLInputElement>) => {
    if (!event.target.files?.length) return;
    setLoading(true);
    const response = await uploadFiles('/api/upload-sql', Array.from(event.target.files));
    await refreshFiles();
    const firstUploaded = response?.uploaded?.[0]?.filename;
    if (firstUploaded) setSelectedFile(firstUploaded);
    setPhase('upload');
    setLoading(false);
  };

  const loadSample = async (name: string) => {
    setLoading(true);
    await api(`/api/load-sample/${encodeURIComponent(name)}`, { method: 'POST' });
    await refreshFiles();
    setSelectedFile(name);
    setPhase('upload');
    setLoading(false);
  };

  const navigateToPhase = (nextPhase: Phase) => {
    if (nextPhase !== 'upload' && !selectedFile) {
      setPhase('upload');
      return;
    }
    setPhase(nextPhase);
  };

  const runDiscover = async () => {
    if (!selectedFile) return;
    startRunLog('discovery', [
      `Starting discovery for ${selectedFile}.`,
      'Parsing SQL into the canonical query dossier.',
      'Resolving routes, coverage, and consistency findings.',
      'Preparing the discovery dossier for reviewer use.',
    ]);
    setLoading(true);
    const response = await api(`/api/discover/${encodeURIComponent(selectedFile)}`, { method: 'POST' });
    setDiscovery(response.discovery);
    hydrateReviewArtifacts(response.discovery);
    setConversion(null);
    setTestResult(null);
    setReport(null);
    setPhase('discover');
    await refreshFiles();
    setActiveRunLog(response.discovery?.run_log || []);
    setLoading(false);
  };

  const runConvert = async () => {
    if (!selectedFile) return;
    startRunLog('conversion', [
      `Starting compiler conversion for ${selectedFile}.`,
      'Applying deterministic compiler rules and effective review patches.',
      'Applying safe first-pass resolutions and validating the converted SQL.',
      'Reducing the review surface to only the conflicts that still need user input.',
    ]);
    setLoading(true);
    const response = await api(`/api/convert/${encodeURIComponent(selectedFile)}?auto_validate=true`, { method: 'POST' });
    applyCombinedConversionResponse(response, 'convert');
    await refreshFiles();
    setLoading(false);
  };

  const runTest = async () => {
    if (!selectedFile) return;
    startRunLog('validation', [
      `Starting synthetic validation for ${selectedFile}.`,
      'Generating scenario-driven synthetic fixtures.',
      'Executing legacy and converted SQL on the generated fixtures.',
      'Summarizing results, likely root cause, and next action.',
    ]);
    setLoading(true);
    const response = await api(`/api/test/${encodeURIComponent(selectedFile)}`, { method: 'POST' });
    setTestResult(response.test);
    setReport(response.report);
    setPhase('test');
    await refreshFiles();
    setActiveRunLog(response.test?.run_log || []);
    setLoading(false);
  };

  const refreshReviewState = async () => {
    if (!selectedFile) return;
    const [reviewsResponse, conversionResponse] = await Promise.all([
      api(`/api/reviews/${encodeURIComponent(selectedFile)}`),
      api(`/api/convert/${encodeURIComponent(selectedFile)}?auto_validate=true`, { method: 'POST' }),
    ]);
    setReviewDecisions(reviewsResponse.decisions || conversionResponse.result?.review_decisions || []);
    setOverrideDrafts(reviewsResponse.effective_overrides || conversionResponse.result?.effective_overrides || {});
    setDecisionDrafts(buildDecisionDrafts(reviewsResponse.decisions || conversionResponse.result?.review_decisions || []));
    setConversion(conversionResponse.result);
    setTestResult(conversionResponse.test || null);
    setReport(conversionResponse.report);
    setActiveRunLog(conversionResponse.test?.run_log || conversionResponse.result?.run_log || []);
  };

  const stageGovernanceDecision = (decisionId: string, action: 'publish' | 'reject') => {
    setGovernanceActionState((prev) => {
      const next = { ...prev };
      if (next[decisionId] === action) {
        delete next[decisionId];
      } else {
        next[decisionId] = action;
      }
      return next;
    });
  };

  const applyGovernanceDecisions = async () => {
    if (!selectedFile) return;
    const actions = Object.entries(governanceActionState).map(([decision_id, action]) => ({ decision_id, action }));
    if (!actions.length) return;
    setLoading(true);
    try {
      await api('/api/governance/actions', {
        method: 'POST',
        body: JSON.stringify({ actions }),
      });
      await refreshReviewState();
      setPhase('review');
      await refreshFiles();
    } finally {
      setLoading(false);
      setGovernanceActionState({});
    }
  };

  const applyReviewDecisions = async () => {
    if (!selectedFile) return;
    const decisions = Object.entries(decisionDrafts)
      .map(([reviewKey, draft]: [string, any]) => materializeDecision(reviewKey, draft, reviewQueue.find((item: any) => item.review_key === reviewKey)))
      .filter(shouldPersistDecision);
    if (!decisions.length) return;
    startRunLog('review', [
      `Applying ${decisions.length} staged review decision(s) for ${selectedFile}.`,
      'Persisting review choices as typed patches or governance candidates.',
      'Rerunning compiler conversion with the updated patch layer.',
      'Refreshing mapping trace, rationalization, and review queue.',
    ]);
    setLoading(true);
    await api(`/api/reviews/${encodeURIComponent(selectedFile)}`, {
      method: 'POST',
      body: JSON.stringify({ decisions }),
    });
    const response = await api(`/api/convert/${encodeURIComponent(selectedFile)}?auto_validate=true`, { method: 'POST' });
    applyCombinedConversionResponse(response, 'convert');
    await refreshFiles();
    setLoading(false);
  };

  const stageRecommendation = (reviewItem: any, recommendation: any) => {
    if (recommendation?.override_key && recommendation?.override_value) {
      setOverrideDrafts((prev) => ({ ...prev, [recommendation.override_key]: recommendation.override_value }));
    }
    setDecisionDrafts((prev) => ({
      ...prev,
      [reviewItem.review_key]: {
        ...prev[reviewItem.review_key],
        review_type: reviewItem.review_type,
        status: prev[reviewItem.review_key]?.status || 'accepted',
        resolution_type:
          recommendation?.action_type === 'kb_update' || recommendation?.action_type?.includes('governance')
            ? 'governance_patch'
          : recommendation?.action_type === 'optimization_advisory' || recommendation?.action_type === 'optimization_governance_candidate'
            ? 'optimization_advisory'
          : recommendation?.action_type === 'unsupported_field'
            ? 'unsupported_field'
          : recommendation?.action_type === 'manual_review'
              ? 'manual_review_note'
            : 'runtime_override',
        override_key: recommendation?.override_key || reviewItem.override_key || prev[reviewItem.review_key]?.override_key || '',
        override_value: recommendation?.override_value || prev[reviewItem.review_key]?.override_value || '',
        recommendation_label: recommendation?.label || prev[reviewItem.review_key]?.recommendation_label || '',
        promote_to_kb:
          prev[reviewItem.review_key]?.promote_to_kb ||
          recommendation?.action_type === 'kb_update' ||
          recommendation?.action_type?.includes('governance') ||
          false,
        reviewer_notes: prev[reviewItem.review_key]?.reviewer_notes || recommendation?.rationale || '',
      },
    }));
  };

  const stageDecisionShortcut = (reviewItem: any, resolutionType: string, options?: { status?: string; promoteToKb?: boolean; notes?: string }) => {
    const status = options?.status || (resolutionType === 'reject_recommendation' ? 'rejected' : 'accepted');
    const overrideKey = reviewItem.override_key || '';
    setDecisionDrafts((prev) => ({
      ...prev,
      [reviewItem.review_key]: {
        ...prev[reviewItem.review_key],
        review_type: reviewItem.review_type,
        status,
        resolution_type: resolutionType,
        override_key: overrideKey,
        override_value: overrideKey ? (overrideDrafts[overrideKey] || prev[reviewItem.review_key]?.override_value || reviewItem.override_value || '') : '',
        promote_to_kb: !!options?.promoteToKb || resolutionType === 'governance_patch',
        reviewer_notes: prev[reviewItem.review_key]?.reviewer_notes || options?.notes || '',
      },
    }));
  };

  const stageRouteChoice = (reviewItem: any, target: string, promoteToKb = false) => {
    const overrideKey = reviewItem.override_key || '';
    if (overrideKey) {
      setOverrideDrafts((prev) => ({ ...prev, [overrideKey]: target }));
    }
    setDecisionDrafts((prev) => ({
      ...prev,
      [reviewItem.review_key]: {
        ...prev[reviewItem.review_key],
        review_type: reviewItem.review_type,
        status: 'accepted',
        resolution_type: promoteToKb ? 'governance_patch' : 'runtime_override',
        override_key: overrideKey,
        override_value: target,
        recommendation_label: `Route to ${target}`,
        promote_to_kb: promoteToKb,
        reviewer_notes: promoteToKb
          ? `Publish ${target} as the reusable route if this pattern generalizes.`
          : `Use ${target} for this file.`,
      },
    }));
  };


  const reviewQueue = useMemo(() => conversion?.review_queue || [], [conversion]);
  const multiTargetReviews = useMemo(() => conversion?.multi_target_reviews || discovery?.multi_target_reviews || [], [conversion, discovery]);
  const consistencyFindings = useMemo(() => conversion?.consistency_findings || discovery?.consistency_findings || [], [conversion, discovery]);
  const patternRecommendations = useMemo(() => discovery?.llm_pattern_recommendations || [], [discovery]);
  const mappingRecommendations = useMemo(() => conversion?.mapping_recommendations || [], [conversion]);
  const criticFindings = useMemo(() => conversion?.critic_findings || [], [conversion]);
  const fragmentRewriteResults = useMemo(() => conversion?.fragment_rewrite_results || [], [conversion]);
  const scenarioPlan = useMemo(() => conversion?.scenario_plan || discovery?.scenario_plan || {}, [conversion, discovery]);
  const querySummary = useMemo(() => conversion?.query_summary || discovery?.query_summary || {}, [conversion, discovery]);
  const triageRecommendation = useMemo(() => testResult?.triage_recommendation || {}, [testResult]);
  const decisionImpactSummary = useMemo(() => testResult?.decision_impact_summary || conversion?.decision_impact_summary || {}, [testResult, conversion]);
  const reviewDeltaSummary = useMemo(() => conversion?.review_delta_summary || {}, [conversion]);
  const effectivePatches = useMemo(() => conversion?.effective_patches || [], [conversion]);
  const dbxOptimizationFindings = useMemo(() => conversion?.dbx_optimization_findings || [], [conversion]);
  const mappingTraceSummary = useMemo(() => conversion?.mapping_trace_summary || report?.mapping_trace_summary || [], [conversion, report]);
  const conversionExplanation = useMemo(
    () => testResult?.conversion_explanation || conversion?.conversion_explanation || report?.conversion_explanation || {},
    [testResult, conversion, report]
  );
  const scoreExplanation = useMemo(
    () => testResult?.score_explanation || conversion?.score_explanation || report?.score_explanation || conversionExplanation?.score_explanation || {},
    [testResult, conversion, report, conversionExplanation]
  );
  const reviewQueueSummary = useMemo(
    () => testResult?.review_queue_summary || conversion?.review_queue_summary || report?.review_queue_summary || {},
    [testResult, conversion, report]
  );
  const cteLineageSummary = useMemo(
    () => discovery?.cte_lineage_summary || conversion?.cte_lineage_summary || testResult?.cte_lineage_summary || report?.cte_lineage_summary || {},
    [discovery, conversion, testResult, report]
  );
  const rationalizationMarkdown = useMemo(() => conversion?.rationalization_markdown || report?.rationalization_markdown || '', [conversion, report]);
  const autoAppliedRecommendations = useMemo(() => conversion?.auto_applied_recommendations || report?.auto_applied_recommendations || [], [conversion, report]);
  const validationGateSummary = useMemo(
    () => testResult?.validation_gate_summary || conversion?.validation_gate_summary || {},
    [testResult, conversion]
  );
  const primaryConflicts = useMemo(
    () => testResult?.primary_conflicts || conversion?.primary_conflicts || [],
    [testResult, conversion]
  );
  const followUpItems = useMemo(
    () => testResult?.follow_up_items || conversion?.follow_up_items || [],
    [testResult, conversion]
  );
  const reusableCandidates = useMemo(
    () => testResult?.reusable_candidates || conversion?.reusable_candidates || [],
    [testResult, conversion]
  );
  const tuningNotes = useMemo(
    () => testResult?.tuning_notes || conversion?.tuning_notes || [],
    [testResult, conversion]
  );
  const traceabilityReport = useMemo(
    () => testResult?.traceability_report || conversion?.traceability_report || {},
    [testResult, conversion]
  );
  const optimizationPatchDetails = useMemo(
    () => (effectivePatches || []).filter((item: any) => item.rule_type === 'dbx_optimization').map(parseOptimizationPatch),
    [effectivePatches]
  );
  const discoveryRunLog = useMemo(() => discovery?.run_log || [], [discovery]);
  const conversionRunLog = useMemo(() => conversion?.run_log || discoveryRunLog, [conversion, discoveryRunLog]);
  const testRunLog = useMemo(() => testResult?.run_log || conversionRunLog, [testResult, conversionRunLog]);
  const validationSummary = useMemo(() => testResult?.validation_summary || {}, [testResult]);
  const routeResolutions = useMemo(() => conversion?.route_resolutions || [], [conversion]);
  const pendingGovernanceDecisions = useMemo(
    () => reusableCandidates.filter((item: any) => item.review_type !== 'dbx_optimization'),
    [reusableCandidates]
  );
  const pendingOptimizationDecisions = useMemo(
    () => reviewDecisions.filter((item: any) => item.scope === 'global' && item.status === 'pending_governance' && item.review_type === 'dbx_optimization'),
    [reviewDecisions]
  );
  const primaryReviewItems = useMemo(
    () => primaryConflicts.filter((item: any) => item.review_type !== 'dbx_optimization' && item.review_type !== 'multi_target_route'),
    [primaryConflicts]
  );
  const primaryRouteItems = useMemo(
    () => primaryConflicts.filter((item: any) => item.review_type === 'multi_target_route'),
    [primaryConflicts]
  );
  const secondaryReviewItems = useMemo(
    () => followUpItems.filter((item: any) => item.review_type !== 'dbx_optimization' && item.review_type !== 'multi_target_route'),
    [followUpItems]
  );
  const stagedDecisionCount = useMemo(() => {
    return Object.entries(decisionDrafts)
      .map(([reviewKey, draft]: [string, any]) => materializeDecision(reviewKey, draft, reviewQueue.find((item: any) => item.review_key === reviewKey)))
      .filter(shouldPersistDecision)
      .filter((decision: any) => {
        const persisted = reviewDecisions.find((item: any) => item.review_key === decision.review_key);
        if (!persisted) return true;
        return comparableDecision(decision) !== comparableDecision({
          ...persisted,
          promote_to_kb: persisted.scope === 'global',
        });
      }).length;
  }, [decisionDrafts, overrideDrafts, reviewQueue, reviewDecisions]);
  const stagedGovernanceCount = Object.keys(governanceActionState).length;
  const resolutionTypes = settings?.review_resolution_types || [
    { value: 'runtime_override', label: 'Apply to this file', description: 'Use this reviewed answer only for the current file and regenerate the SQL.' },
    { value: 'governance_patch', label: 'Submit reusable rule', description: 'Create a governance candidate that can later become a reusable published rule.' },
    { value: 'unsupported_field', label: 'Mark unsupported', description: 'Record that there is no valid target yet and compile a safe placeholder such as NULL.' },
    { value: 'optimization_advisory', label: 'Keep as tuning note', description: 'Persist a Databricks tuning note without changing the compiled SQL.' },
    { value: 'manual_review_note', label: 'Record review note', description: 'Keep reviewer rationale or follow-up notes without changing the compiled SQL.' },
    { value: 'reject_recommendation', label: 'Reject recommendation', description: 'Record that the surfaced recommendation was reviewed and should not be applied.' },
  ];
  const resolutionTypeLookup = useMemo(
    () => Object.fromEntries((resolutionTypes || []).map((item: any) => [item.value, item])),
    [resolutionTypes]
  );
  const stagedActionPreview = useMemo(() => {
    return Object.entries(decisionDrafts)
      .map(([reviewKey, draft]: [string, any]) => materializeDecision(reviewKey, draft, reviewQueue.find((item: any) => item.review_key === reviewKey)))
      .filter(shouldPersistDecision)
      .map((decision: any) => {
        const resolution = resolutionTypeLookup[decision.resolution_type] || { label: decision.resolution_type, description: '' };
        const sqlChanging = ['runtime_override', 'unsupported_field'].includes(decision.resolution_type) || (!!decision.override_key && !!decision.override_value && decision.resolution_type === 'governance_patch');
        const scopeText = decision.promote_to_kb ? 'Reusable candidate' : 'Local to this file';
        return {
          key: decision.review_key,
          title: `${decision.review_key} · ${resolution.label}`,
          meta: `${scopeText} | ${sqlChanging ? 'Changes generated SQL' : 'Changes governance/metadata only'}`,
          body: decision.reviewer_notes || resolution.description || 'No additional reviewer note.',
        };
      });
  }, [decisionDrafts, overrideDrafts, reviewQueue, resolutionTypeLookup]);
  const displayActionPreview = useMemo(
    () =>
      stagedActionPreview.map((item) => ({
        ...item,
        title: String(item.title || '').replace(/[^ -~]/g, ' ').replace(/\s+/g, ' ').trim(),
      })),
    [stagedActionPreview]
  );

  const steps = [
    { id: 'upload' as Phase, label: 'Upload & Configure', desc: 'Load SQL files and workbook context', icon: Upload },
    { id: 'discover' as Phase, label: 'Discovery Dossier', desc: 'Build AST-backed query dossier', icon: Search },
    { id: 'convert' as Phase, label: 'Compiler Output', desc: 'Produce deterministic Databricks SQL', icon: ArrowLeftRight },
    { id: 'review' as Phase, label: 'Review & Rerun', desc: 'Human-in-the-loop decisions and overrides', icon: ClipboardCheck },
    { id: 'test' as Phase, label: 'Synthetic Validation', desc: 'Run scenario-driven fixtures and compare outputs', icon: FlaskConical },
  ];
  const stepIndex = steps.findIndex((step) => step.id === phase);

  return (
    <div className="flex flex-col h-full">
      <div className="border-b border-[#E6D5C3] bg-white px-8 pt-5 pb-0">
        <div className="flex items-center gap-3 mb-4">
          <span className="text-sm font-bold text-gray-800">{selectedFile || 'Migration Workspace'}</span>
          {selectedFile && <span className="text-[10px] font-bold uppercase px-2 py-0.5 rounded-full bg-[#FFF0F3] text-[#B5485D]">{phase}</span>}
        </div>
        <div className="flex items-center max-w-5xl pb-0 overflow-x-auto">
          {steps.map((step, index) => (
            <div key={step.id} className="flex items-center flex-1 min-w-[180px]">
              <button
                onClick={() => navigateToPhase(step.id)}
                className={cn(
                  'flex items-center gap-2 pb-3 border-b-2 transition-colors',
                  index === stepIndex ? 'border-[#B5485D] text-[#B5485D]' : index < stepIndex ? 'border-green-500 text-green-600' : 'border-transparent text-gray-400 hover:text-gray-600'
                )}
              >
                <div
                  className={cn(
                    'w-7 h-7 rounded-full flex items-center justify-center text-xs font-bold',
                    index === stepIndex && 'bg-[#B5485D] text-white',
                    index < stepIndex && 'bg-green-500 text-white',
                    index > stepIndex && 'bg-gray-100 text-gray-400'
                  )}
                >
                  {index < stepIndex ? <CheckCircle2 className="w-4 h-4" /> : <step.icon className="w-3.5 h-3.5" />}
                </div>
                <div className="text-left hidden sm:block">
                  <p className="text-xs font-bold">{step.label}</p>
                  <p className="text-[10px] text-gray-400 font-normal">{step.desc}</p>
                </div>
              </button>
              {index < steps.length - 1 && <div className="flex-1 h-px bg-gray-200 mx-3 mb-3" />}
            </div>
          ))}
        </div>
      </div>

      <div ref={contentRef} className="flex-1 overflow-y-auto p-8">
        {loading && (
          <div className="flex items-center justify-center min-h-[40vh]">
            <div className="text-center max-w-3xl w-full">
              <Loader2 className="w-10 h-10 text-[#B5485D] animate-spin mx-auto mb-3" />
              <p className="text-sm font-bold text-gray-800">
                {phase === 'review'
                  ? 'Applying review decisions and rerunning conversion...'
                  : phase === 'test'
                    ? 'Executing discovery-driven synthetic validation...'
                    : phase === 'convert'
                      ? 'Running compiler and bounded agent workflow...'
                      : 'Processing...'}
              </p>
              <p className="text-xs text-gray-400 mt-1">This can take a few moments.</p>
              <div className="mt-6 text-left">
                <RunTimelineCard items={activeRunLog} title="Current Run" />
              </div>
            </div>
          </div>
        )}

        {!loading && phase === 'upload' && (
          <div className="space-y-6">
            <div className="card">
              <h3 className="text-sm font-bold text-gray-800 mb-3 flex items-center gap-2"><Database className="w-4 h-4 text-[#B5485D]" /> Knowledge Base Status</h3>
              {kbStats ? (
                <div className="grid grid-cols-6 lg:grid-cols-12 gap-3">
                  {[
                    { label: 'Version', val: kbStats.version?.slice(0, 8) || 'n/a' },
                    { label: 'Tables', val: kbStats.table_mappings },
                    { label: 'Columns', val: kbStats.column_mappings },
                    { label: 'Enums', val: kbStats.enumerations },
                    { label: 'Patterns', val: kbStats.patterns },
                    { label: 'History', val: kbStats.history_rules },
                    { label: 'Keys', val: kbStats.table_keys },
                    { label: 'Joins', val: kbStats.table_joins },
                    { label: 'Route Rules', val: (kbStats.workbook_route_rules || 0) + (kbStats.supplemental_route_rules || 0) },
                    { label: 'Derived Rules', val: (kbStats.workbook_derived_rules || 0) + (kbStats.supplemental_column_rules || 0) },
                    { label: 'Target Entities', val: kbStats.target_entity_registry || 0 },
                    { label: 'Join Paths', val: kbStats.join_path_registry || 0 },
                    { label: 'KB Findings', val: kbStats.consistency_findings || 0 },
                  ].map((stat) => (
                    <div key={stat.label} className="text-center p-3 bg-[#FFF0F3] rounded-xl">
                      <p className="text-xl font-black text-[#B5485D]">{stat.val || 0}</p>
                      <p className="text-[10px] text-gray-500 font-bold uppercase">{stat.label}</p>
                    </div>
                  ))}
                </div>
              ) : (
                <p className="text-xs text-gray-400">No knowledge base loaded</p>
              )}
            </div>

            <div className="card">
              <h3 className="text-sm font-bold text-gray-800 mb-3 flex items-center gap-2"><Upload className="w-4 h-4 text-[#B5485D]" /> Upload SQL Files</h3>
              <label className="block border-2 border-dashed border-[#E6D5C3] rounded-xl p-8 text-center cursor-pointer hover:border-[#B5485D] transition-colors">
                <Upload className="w-8 h-8 text-gray-300 mx-auto mb-2" />
                <p className="text-sm text-gray-500">Drop .sql or .txt files here, or click to browse</p>
                <input type="file" multiple accept=".sql,.txt" className="hidden" onChange={handleUpload} />
              </label>
              {sampleFiles.length > 0 && (
                <div className="mt-4">
                  <p className="text-xs text-gray-400 mb-2">Or load from Input Docs:</p>
                  <div className="flex gap-2 flex-wrap">
                    {sampleFiles.map((file) => (
                      <button key={file} onClick={() => loadSample(file)} className="text-[10px] font-bold px-3 py-1.5 bg-[#FFF3EE] text-[#E8732A] rounded-lg border border-orange-100 hover:bg-orange-100 transition-colors">
                        {file}
                      </button>
                    ))}
                  </div>
                </div>
              )}
            </div>

            {files.length > 0 && (
              <div className="card">
                <h3 className="text-sm font-bold text-gray-800 mb-3">Uploaded Files</h3>
                <div className="space-y-2">
                  {files.map((file) => (
                    <button
                      key={file.filename}
                      onClick={() => setSelectedFile(file.filename)}
                      className={cn('w-full flex items-center gap-3 p-3 rounded-xl transition-colors text-left', selectedFile === file.filename ? 'bg-[#FFF0F3] border border-[#B5485D]/20' : 'hover:bg-gray-50')}
                    >
                      <span className="text-xs font-bold text-gray-700 flex-1">{file.filename}</span>
                      <span className="text-[10px] text-gray-400">{file.lines} lines</span>
                      <span className="text-[10px] text-gray-400">review: {file.review_queue_count ?? 0}</span>
                      <span className={cn('text-[10px] font-bold px-2 py-0.5 rounded-full', file.status === 'pending' && 'bg-gray-100 text-gray-500', file.status === 'discovered' && 'bg-blue-50 text-blue-600', file.status === 'converted' && 'bg-green-50 text-green-600', file.status === 'tested' && 'bg-purple-50 text-purple-600', file.status === 'reported' && 'bg-emerald-50 text-emerald-600')}>{file.status}</span>
                    </button>
                  ))}
                </div>
              </div>
            )}

            {selectedFile && (
              <div className="card border-[#F3C9D1] bg-[#FFF0F3]/50">
                <div className="flex items-start justify-between gap-4">
                  <div>
                    <p className="text-xs font-bold text-gray-800">Selected file</p>
                    <p className="text-sm text-[#B5485D] font-bold mt-1">{selectedFile}</p>
                    <p className="text-[11px] text-gray-500 mt-2">
                      Next step: build the discovery dossier, then run the compiler, review decisions, and validate with synthetic tests.
                    </p>
                  </div>
                  <div className="flex flex-wrap gap-3 justify-end">
                    <button onClick={runDiscover} className="btn-primary shadow-lg">Build Discovery Dossier <ArrowRight className="w-4 h-4" /></button>
                    {discovery && <button onClick={() => setPhase('discover')} className="text-xs font-bold px-4 py-2 rounded-lg border border-[#F3C9D1] text-[#B5485D] bg-white hover:bg-[#FFF0F3]">Open Discovery</button>}
                    {conversion && <button onClick={() => setPhase('convert')} className="text-xs font-bold px-4 py-2 rounded-lg border border-[#F3C9D1] text-[#B5485D] bg-white hover:bg-[#FFF0F3]">Open Compiler Output</button>}
                    {testResult && <button onClick={() => setPhase('test')} className="text-xs font-bold px-4 py-2 rounded-lg border border-[#F3C9D1] text-[#B5485D] bg-white hover:bg-[#FFF0F3]">Open Validation</button>}
                  </div>
                </div>
              </div>
            )}
          </div>
        )}

        {!loading && phase === 'discover' && !discovery && (
          <WorkflowPromptCard
            title={selectedFile ? 'Discovery has not been run yet' : 'No file selected'}
            body={
              selectedFile
                ? `Build the AST-backed discovery dossier for ${selectedFile} before moving to conversion.`
                : 'Upload or load a SQL file first. The workspace cannot build discovery, conversion, review, or testing without a selected file.'
            }
            actions={
              selectedFile
                ? [
                    { label: 'Build Discovery Dossier', onClick: runDiscover },
                    { label: 'Back to Upload', onClick: () => setPhase('upload'), tone: 'secondary' },
                  ]
                : [{ label: 'Go to Upload', onClick: () => setPhase('upload') }]
            }
          />
        )}

        {!loading && phase === 'discover' && discovery && (
          <div className="space-y-6">
            <QuerySummaryCard summary={querySummary} />
            <RunSummaryCard items={discoveryRunLog} title="Discovery Completed" />
            <SourceSqlCard sql={discovery.statement_sql || ''} filename={selectedFile || 'source.sql'} />
            <div className="grid grid-cols-8 gap-4">
              <div className="card text-center">
                <p className="text-3xl font-black text-[#B5485D]">{discovery.complexity?.level}</p>
                <p className="text-[10px] text-gray-500 font-bold uppercase mt-1">Complexity ({discovery.complexity?.score})</p>
              </div>
              <div className="card text-center">
                <p className="text-3xl font-black text-[#B5485D]">{discovery.coverage?.coverage_pct || 0}%</p>
                <p className="text-[10px] text-gray-500 font-bold uppercase mt-1">Mapping Coverage</p>
              </div>
              <div className="card text-center">
                <p className="text-3xl font-black text-[#B5485D]">{discovery.tables?.length || 0}</p>
                <p className="text-[10px] text-gray-500 font-bold uppercase mt-1">Physical Tables</p>
              </div>
              <div className="card text-center">
                <p className="text-3xl font-black text-[#B5485D]">{discovery.ctes?.length || 0}</p>
                <p className="text-[10px] text-gray-500 font-bold uppercase mt-1">CTEs</p>
              </div>
              <div className="card text-center">
                <p className="text-3xl font-black text-[#B5485D]">{discovery.multi_target_reviews?.length || 0}</p>
                <p className="text-[10px] text-gray-500 font-bold uppercase mt-1">Multi-target Reviews</p>
              </div>
              <div className="card text-center">
                <p className="text-3xl font-black text-orange-600">{consistencyFindings.length}</p>
                <p className="text-[10px] text-gray-500 font-bold uppercase mt-1">Consistency Findings</p>
              </div>
              <div className="card text-center">
                <p className="text-3xl font-black text-blue-600">{patternRecommendations.length}</p>
                <p className="text-[10px] text-gray-500 font-bold uppercase mt-1">AI Pattern Recs</p>
              </div>
            </div>
            <div className="grid grid-cols-2 gap-4">
              <TextListCard
                title="Physical Tables"
                items={(discovery.tables || []).map((item: string) => ({
                  key: item,
                  title: item,
                }))}
                emptyText="No physical tables detected."
              />
              <ScenarioPlanCard title="Scenario Plan" value={scenarioPlan} />
            </div>
            <div className="grid grid-cols-2 gap-4">
              <CteDependencyGraphCard ctes={discovery.ctes || []} summary={cteLineageSummary} />
              <TextListCard
                title="Detected Migration Patterns"
                tone="warning"
                items={(discovery.detected_patterns || []).map((item: any) => ({
                  key: item.code,
                  title: item.label || item.code,
                  meta: `${item.severity || 'medium'} | ${item.code}`,
                  body: item.evidence || '',
                }))}
                emptyText="No significant migration patterns were detected."
              />
            </div>
            {patternRecommendations.length > 0 && (
              <TextListCard
                title="AI Pattern Recommendations"
                tone="warning"
                items={patternRecommendations.map((item: any) => ({
                  key: `${item.pattern_code}-${item.label}`,
                  title: item.label || item.pattern_code,
                  meta: `${item.pattern_code} | confidence ${Math.round((item.confidence || 0) * 100)}% | ${item.source}`,
                  body: item.why || '',
                  lines: (item.evidence_spans || []).slice(0, 4).map((value: string) => `Evidence: ${value}`),
                }))}
              />
            )}
            {discovery.multi_target_reviews?.length > 0 && (
              <TextListCard
                title="Rule Candidates and Multi-target Routes"
                tone="warning"
                items={discovery.multi_target_reviews.map((item: any) => ({
                  key: item.review_key,
                  title: item.source_table,
                  meta: `${item.reviewer_state_label || item.state || 'candidate'} | ${item.reviewer_scope_label || item.active_scope || 'none'}`,
                  body: item.reviewer_recommendation || item.summary || '',
                  lines: (item.candidate_targets || []).slice(0, 4).map((candidate: any) => `Possible target: ${candidate.target} (${candidate.mapped_column_count} mapped columns)`),
                }))}
              />
            )}
            {consistencyFindings.length > 0 && (
              <TextListCard
                title="Governance and Consistency Findings"
                tone="warning"
                items={consistencyFindings.slice(0, 10).map((item: any) => ({
                  key: item.finding_id,
                  title: item.subject || item.finding_id,
                  meta: `${item.category} | ${item.reviewer_state_label || item.state || item.status} | ${item.reviewer_scope_label || item.active_scope || 'none'}`,
                  body: item.reviewer_recommendation || item.impact || item.recommended_resolution || '',
                }))}
              />
            )}
            {discovery.coverage?.unmapped_columns?.length > 0 && (
              <div className="card border-orange-200 bg-orange-50/30">
                <h3 className="text-sm font-bold text-orange-700 mb-2 flex items-center gap-2"><AlertTriangle className="w-4 h-4" /> Unmapped Columns</h3>
                <div className="flex flex-wrap gap-2">
                  {discovery.coverage.unmapped_columns.map((column: string) => (
                    <span key={column} className="text-[10px] font-bold px-2 py-1 bg-orange-100 text-orange-700 rounded-lg">{column}</span>
                  ))}
                </div>
              </div>
            )}
            <details className="card">
              <summary className="text-sm font-bold text-gray-700 cursor-pointer">Advanced Details</summary>
              <div className="mt-4 space-y-4">
                <RunTimelineCard items={discoveryRunLog} />
                <JsonPanel title="Detailed Discovery Payload" value={{ joins: discovery.joins, predicates: discovery.predicates, case_blocks: discovery.case_blocks }} />
              </div>
            </details>
            <div className="flex justify-end">
              <button onClick={runConvert} className="btn-primary shadow-lg">Run Compiler + AI Conversion <ArrowRight className="w-4 h-4" /></button>
            </div>
          </div>
        )}

        {!loading && phase === 'convert' && conversion && (
          <div className="space-y-6">
            <QuerySummaryCard summary={querySummary} />
            <RunSummaryCard items={conversionRunLog} title="Compiler Run Completed" />
            <CompactCompilerSummaryRow
              value={scoreExplanation}
              modelUsed={conversion.model_used || 'n/a'}
            />
            <div className="grid grid-cols-1 xl:grid-cols-[minmax(0,1.65fr),360px] gap-6 items-start">
              <div className="space-y-4">
                <CodePane title="Converted Databricks SQL" code={conversion.converted_sql || ''} filename={`${selectedFile || 'converted'}.dbx.sql`} />
                <AutoAppliedMappingsCard items={autoAppliedRecommendations} />
              </div>
              <ValidationGateCard summary={validationGateSummary} />
            </div>

            {primaryConflicts.length > 0 ? (
              <div className="card border-[#F3C9D1] bg-[#FFF0F3]/20">
                <div className="flex items-start justify-between gap-4 mb-4">
                  <div>
                    <h3 className="text-sm font-bold text-[#7F3143] flex items-center gap-2">
                      <ClipboardCheck className="w-4 h-4 text-[#B5485D]" /> Conflicts Needing Input
                    </h3>
                    <p className="text-[11px] text-[#9A3D50] mt-1">
                      These are the only conflicts surfaced by default because they block trust in the current output, are tied to failed validation checks, or still need an explicit route decision for this file.
                    </p>
                  </div>
                  <div className="flex flex-wrap gap-2">
                    <ReviewStateChip label={`${primaryConflicts.length} needing input`} tone="rose" />
                    {validationGateSummary?.linked_conflict_count ? (
                      <ReviewStateChip label={`${validationGateSummary.linked_conflict_count} linked to validation`} tone="orange" />
                    ) : null}
                  </div>
                </div>

                {primaryRouteItems.length > 0 ? (
                  <div className="space-y-4 mb-4">
                    {primaryRouteItems.map((item: any) => {
                      const selectedTarget = decisionDrafts[item.review_key]?.override_value || overrideDrafts[item.override_key || ''] || item.active_target || '';
                      const promoteSelection = Boolean(decisionDrafts[item.review_key]?.promote_to_kb);
                      return (
                        <div key={item.review_key} className="rounded-xl border border-orange-100 bg-white p-4">
                          <div className="flex items-start justify-between gap-4 mb-3">
                            <div>
                              <p className="text-xs font-bold text-gray-800">{item.source_table || item.title || item.review_key}</p>
                              <p className="text-[11px] text-gray-600 mt-1">{item.why_now || item.summary}</p>
                              <p className="text-[11px] text-orange-700 mt-2">{item.recommended_action_label || 'Choose the route to use for this file.'}</p>
                            </div>
                            <ReviewStateChip label={selectedTarget ? 'selection staged' : 'select route'} tone={selectedTarget ? 'green' : 'orange'} />
                          </div>
                          <div className="grid grid-cols-1 lg:grid-cols-2 gap-3">
                            {(item.candidate_targets || []).map((candidate: any) => (
                              <div
                                key={candidate.target}
                                className={cn(
                                  'rounded-xl border p-3',
                                  selectedTarget === candidate.target ? 'bg-[#FFF0F3] border-[#F3C9D1]' : 'bg-orange-50 border-orange-100'
                                )}
                              >
                                <button type="button" onClick={() => stageRouteChoice(item, candidate.target, false)} className="w-full text-left">
                                  <div className="flex items-start justify-between gap-3">
                                    <div>
                                      <p className="text-[11px] font-bold text-gray-800">{candidate.target}</p>
                                      <p className="text-[10px] text-gray-500 mt-1">Mapped columns: {candidate.mapped_column_count}</p>
                                    </div>
                                    <ReviewStateChip
                                      label={selectedTarget === candidate.target ? 'selected' : item.active_target === candidate.target ? 'current route' : 'available'}
                                      tone={selectedTarget === candidate.target ? 'rose' : item.active_target === candidate.target ? 'orange' : 'neutral'}
                                    />
                                  </div>
                                  {candidate.columns?.length ? <p className="text-[10px] text-gray-500 mt-2">{candidate.columns.slice(0, 6).join(', ')}</p> : null}
                                </button>
                              </div>
                            ))}
                          </div>
                          <div className="flex flex-wrap gap-2 mt-3">
                            <ChoiceChip
                              label="Use selected route for this file"
                              description="Keeps the route local to this SQL."
                              active={!!selectedTarget && !promoteSelection}
                              onClick={() => selectedTarget && stageRouteChoice(item, selectedTarget, false)}
                              tone="rose"
                              disabled={!selectedTarget}
                            />
                            <ChoiceChip
                              label="Use selected route and submit reusable rule"
                              description="Stages the same route as reusable knowledge."
                              active={!!selectedTarget && promoteSelection}
                              onClick={() => selectedTarget && stageRouteChoice(item, selectedTarget, true)}
                              tone="green"
                              disabled={!selectedTarget}
                            />
                          </div>
                        </div>
                      );
                    })}
                  </div>
                ) : null}

                {primaryReviewItems.length > 0 ? (
                  <div className="space-y-4">
                    {primaryReviewItems.map((item: any) => {
                      const decisionDraft = decisionDrafts[item.review_key] || {};
                      const overrideKey = decisionDraft.override_key || item.override_key || '';
                      const routeInfo = currentRouteForItem(item, routeResolutions);
                      const reviewerText = describeReviewItem(item, routeInfo);
                      const selectedDecision = summarizeRecommendationChoice(item, decisionDraft, overrideDrafts, resolutionTypeLookup);
                      const recommendationButtons = (item.recommendations || []).slice(0, 3);
                      return (
                        <div key={item.review_key} className="rounded-xl border border-[#F3C9D1] bg-white p-4">
                          <div className="flex items-start justify-between gap-4 mb-3">
                            <div>
                              <p className="text-xs font-bold text-gray-900">{item.title || item.review_key}</p>
                              <p className="text-[11px] text-gray-600 mt-1">{reviewerText.what}</p>
                              <p className="text-[11px] text-[#B5485D] mt-2">{item.why_now || reviewerText.ask}</p>
                            </div>
                            <div className="flex flex-wrap gap-2 justify-end">
                              <ReviewStateChip label={item.blocking ? 'blocking now' : 'needs review'} tone={item.blocking ? 'rose' : 'orange'} />
                              {item.failure_linked_checks?.length ? <ReviewStateChip label={`linked to ${item.failure_linked_checks.length} failed check(s)`} tone="orange" /> : null}
                              {selectedDecision ? <ReviewStateChip label={selectedDecision.label} tone="green" /> : null}
                            </div>
                          </div>

                          <div className="grid grid-cols-1 lg:grid-cols-[1fr,260px] gap-4">
                            <div>
                              <p className="text-[10px] font-bold uppercase text-gray-400 mb-2">Recommended next action</p>
                              <p className="text-[11px] text-gray-700">{item.recommended_action_label || reviewerText.recommendation}</p>
                              {routeInfo?.resolvedTarget ? (
                                <p className="text-[11px] text-gray-500 mt-2">Current active route: {routeInfo.resolvedTarget}</p>
                              ) : null}
                              {recommendationButtons.length ? (
                                <div className="flex flex-wrap gap-2 mt-3">
                                  {recommendationButtons.map((recommendation: any) => (
                                    <ChoiceChip
                                      key={`${item.review_key}-${recommendation.label}`}
                                      label={recommendation.label || 'Apply recommendation'}
                                      description={recommendation.why || recommendation.rationale || ''}
                                      active={decisionDraft.recommendation_label === recommendation.label}
                                      recommended={recommendation.recommended}
                                      onClick={() => stageRecommendation(item, recommendation)}
                                      tone={recommendation.action_type === 'unsupported_field' ? 'orange' : recommendation.action_type?.includes('governance') ? 'green' : 'rose'}
                                    />
                                  ))}
                                </div>
                              ) : null}
                            </div>

                            <div className="rounded-xl border border-gray-100 bg-gray-50/70 p-3">
                              <p className="text-[10px] font-bold uppercase text-gray-400 mb-2">Selected decision</p>
                              {selectedDecision ? (
                                <div className="space-y-2">
                                  <p className="text-xs font-bold text-gray-800">{selectedDecision.label}</p>
                                  <p className="text-[11px] text-gray-600">{selectedDecision.scope}</p>
                                  <p className="text-[11px] text-gray-600">{selectedDecision.effect}</p>
                                  {selectedDecision.value ? <p className="text-[11px] font-mono text-gray-700 break-all">{selectedDecision.value}</p> : null}
                                </div>
                              ) : (
                                <p className="text-[11px] text-gray-500">No decision staged yet.</p>
                              )}
                            </div>
                          </div>

                          <details className="rounded-xl border border-gray-100 bg-gray-50/70 p-3 mt-3">
                            <summary className="text-[11px] font-bold text-gray-700 cursor-pointer">Advanced choice controls</summary>
                            <div className="mt-3 space-y-3">
                              <div className="flex flex-wrap gap-2">
                                <ChoiceChip
                                  label="Apply to this file"
                                  description="Uses the current recommendation locally."
                                  active={decisionDraft.resolution_type === 'runtime_override'}
                                  onClick={() => stageDecisionShortcut(item, 'runtime_override')}
                                  tone="rose"
                                />
                                <ChoiceChip
                                  label="Submit reusable rule"
                                  description="Stages the decision as reusable knowledge."
                                  active={decisionDraft.resolution_type === 'governance_patch' || !!decisionDraft.promote_to_kb}
                                  onClick={() => stageDecisionShortcut(item, 'governance_patch', { promoteToKb: true })}
                                  tone="green"
                                />
                                <ChoiceChip
                                  label="Mark unsupported"
                                  description="Records that there is no valid target yet."
                                  active={decisionDraft.resolution_type === 'unsupported_field'}
                                  onClick={() => stageDecisionShortcut(item, 'unsupported_field')}
                                  tone="orange"
                                />
                                <ChoiceChip
                                  label="Reject recommendation"
                                  description="Records that the surfaced recommendation should not be applied."
                                  active={decisionDraft.resolution_type === 'reject_recommendation'}
                                  onClick={() => stageDecisionShortcut(item, 'reject_recommendation', { status: 'rejected' })}
                                  tone="gray"
                                />
                              </div>
                              {overrideKey ? (
                                <input
                                  value={overrideDrafts[overrideKey] || decisionDraft.override_value || ''}
                                  onChange={(event) => setOverrideDrafts((prev) => ({ ...prev, [overrideKey]: event.target.value }))}
                                  placeholder="Override value"
                                  className="w-full rounded-xl border border-gray-200 px-3 py-2 text-xs text-gray-700 focus:outline-none focus:ring-2 focus:ring-[#B5485D]/20"
                                />
                              ) : null}
                              <input
                                value={decisionDraft.reviewer_notes || ''}
                                onChange={(event) => setDecisionDrafts((prev) => ({
                                  ...prev,
                                  [item.review_key]: {
                                    ...prev[item.review_key],
                                    review_type: item.review_type,
                                    status: prev[item.review_key]?.status || 'accepted',
                                    resolution_type: prev[item.review_key]?.resolution_type || 'manual_review_note',
                                    override_key: overrideKey,
                                    reviewer_notes: event.target.value,
                                  },
                                }))}
                                placeholder="Reviewer note or rationale"
                                className="w-full rounded-xl border border-gray-200 px-3 py-2 text-xs text-gray-700 focus:outline-none focus:ring-2 focus:ring-[#B5485D]/20"
                              />
                            </div>
                          </details>
                        </div>
                      );
                    })}
                  </div>
                ) : null}

                <div className="flex items-center justify-between gap-3 mt-4 pt-4 border-t border-[#F3C9D1]">
                  <p className="text-[11px] text-gray-500">
                    Stage only the conflicts above if you want the compiler to rerun with updated decisions. Follow-up items and reusable approvals are available separately.
                  </p>
                  <div className="flex gap-3">
                    <button onClick={() => setPhase('review')} className="text-[11px] font-bold px-4 py-2 rounded-xl bg-white border border-[#F3C9D1] text-[#B5485D] hover:bg-[#FFF0F3]">
                      Open follow-up review
                    </button>
                    <button
                      onClick={applyReviewDecisions}
                      disabled={stagedDecisionCount === 0}
                      className={cn('btn-primary shadow-lg', stagedDecisionCount === 0 && 'opacity-50 cursor-not-allowed')}
                    >
                      Apply Decisions & Rerun <ArrowRight className="w-4 h-4" />
                    </button>
                  </div>
                </div>
              </div>
            ) : (
              <div className="card border-green-200 bg-green-50/20">
                <div className="flex items-start justify-between gap-4">
                  <div>
                    <h3 className="text-sm font-bold text-green-800">No additional input is required for this first pass</h3>
                    <p className="text-[11px] text-green-700 mt-1">
                      The converted SQL is already available, validation did not surface conflicts that need manual input now, and everything else has been moved into follow-up details.
                    </p>
                  </div>
                  <ReviewStateChip label="ready to trust" tone="green" />
                </div>
                <div className="flex justify-end gap-3 mt-4">
                  <button onClick={() => setPhase('review')} className="text-[11px] font-bold px-4 py-2 rounded-xl bg-white border border-green-200 text-green-700 hover:bg-green-100">
                    Open follow-up review
                  </button>
                </div>
              </div>
            )}

            <TraceabilityReportCard value={traceabilityReport} rationalizationMarkdown={rationalizationMarkdown} />

            <details className="card">
              <summary className="text-sm font-bold text-gray-700 cursor-pointer">Advanced details</summary>
              <div className="mt-4 space-y-4">
                <RunTimelineCard items={conversionRunLog} />
                <MappingTraceCard items={mappingTraceSummary} />
                <MarkdownCard title="Full Rationalization Narrative" markdown={rationalizationMarkdown} />
                {tuningNotes.length > 0 || dbxOptimizationFindings.length > 0 ? (
                  <OptimizationAdvisoryCard findings={dbxOptimizationFindings} patches={optimizationPatchDetails} decisions={reviewDecisions} />
                ) : null}
              </div>
            </details>
          </div>
        )}

        {!loading && phase === 'convert' && !conversion && (
          <WorkflowPromptCard
            title={selectedFile ? 'Compiler output is not available yet' : 'No file selected'}
            body={
              !selectedFile
                ? 'Upload or load a SQL file first.'
                : discovery
                  ? `Run the compiler for ${selectedFile} to generate Databricks SQL and review items.`
                  : `Run discovery for ${selectedFile} first. Conversion depends on the discovery dossier.`
            }
            actions={
              !selectedFile
                ? [{ label: 'Go to Upload', onClick: () => setPhase('upload') }]
                : discovery
                  ? [
                      { label: 'Run Compiler + AI Conversion', onClick: runConvert },
                      { label: 'Open Discovery', onClick: () => setPhase('discover'), tone: 'secondary' },
                    ]
                  : [
                      { label: 'Build Discovery Dossier', onClick: runDiscover },
                      { label: 'Back to Upload', onClick: () => setPhase('upload'), tone: 'secondary' },
                    ]
            }
          />
        )}

        {!loading && phase === 'review' && conversion && (
          <div className="space-y-6">
            <QuerySummaryCard summary={querySummary} />
            <RunSummaryCard items={conversionRunLog} title="Review Preparation Completed" />
            <AutoAppliedMappingsCard items={autoAppliedRecommendations} />
            <ReviewQueueGuideCard summary={reviewQueueSummary} />
            <RouteContextCard routeResolutions={routeResolutions} />
            {(pendingGovernanceDecisions.length > 0 || pendingOptimizationDecisions.length > 0) && (
              <details className="card border-orange-200 bg-orange-50/20">
                <summary className="flex items-center justify-between gap-3 cursor-pointer">
                  <div>
                    <h3 className="text-sm font-bold text-orange-800">Reusable Decisions Waiting For Approval</h3>
                    <p className="text-[11px] text-orange-700 mt-1">
                      These decisions are already active for the current file. This step only decides whether the same answer should become reusable knowledge for future files.
                    </p>
                  </div>
                  <div className="flex flex-wrap gap-2">
                    <ReviewStateChip label={`${pendingGovernanceDecisions.length + pendingOptimizationDecisions.length} pending`} tone="orange" />
                    <ReviewStateChip label={`${stagedGovernanceCount} staged`} tone="rose" />
                  </div>
                </summary>
                <div className="space-y-3 mt-4">
                  {pendingGovernanceDecisions.map((item: any) => (
                    <ReusableDecisionComparisonCard
                      key={item.decision_id}
                      item={item}
                      variant="rule"
                      selectedAction={governanceActionState[item.decision_id] || null}
                      onDecision={stageGovernanceDecision}
                    />
                  ))}
                  {pendingOptimizationDecisions.map((item: any) => (
                    <ReusableDecisionComparisonCard
                      key={item.decision_id}
                      item={item}
                      variant="optimization"
                      selectedAction={governanceActionState[item.decision_id] || null}
                      onDecision={stageGovernanceDecision}
                    />
                  ))}
                </div>
                <div className="flex items-center justify-between gap-3 mt-4 pt-4 border-t border-orange-100">
                  <p className="text-[11px] text-orange-700">
                    Select publish or keep-local for as many reusable items as you want. Nothing executes until you apply the staged reusable decisions.
                  </p>
                  <button
                    onClick={applyGovernanceDecisions}
                    disabled={stagedGovernanceCount === 0}
                    className={cn('text-[11px] font-bold px-4 py-2 rounded-xl bg-white border border-orange-200 text-orange-700 hover:bg-orange-100', stagedGovernanceCount === 0 && 'opacity-50 cursor-not-allowed')}
                  >
                    Apply Reusable Decisions ({stagedGovernanceCount})
                  </button>
                </div>
              </details>
            )}

            {multiTargetReviews.length > 0 && (
              <div className="card border-orange-200 bg-orange-50/20">
                <div className="flex items-start justify-between gap-4 mb-4">
                  <div>
                    <h3 className="text-sm font-bold text-orange-700 flex items-center gap-2"><AlertTriangle className="w-4 h-4" /> Route Confirmations</h3>
                    <p className="text-[11px] text-orange-700 mt-1">These source tables map to more than one possible target. Confirm the route for this file. Publish it only if the same route should be reused later.</p>
                  </div>
                  {multiTargetReviews.some((item: any) => item.active_target) && (
                    <button
                      onClick={() => multiTargetReviews.forEach((item: any) => item.active_target && stageRouteChoice(item, item.active_target, false))}
                      className="text-[10px] font-bold px-3 py-1.5 rounded-lg bg-white border border-orange-200 text-orange-700 hover:bg-orange-100"
                    >
                      Confirm displayed routes
                    </button>
                  )}
                </div>
                <div className="space-y-4">
                  {multiTargetReviews.map((item: any) => (
                    <div key={item.review_key} className="rounded-xl border border-orange-100 bg-white p-4">
                      {(() => {
                        const selectedTarget = decisionDrafts[item.review_key]?.override_value || overrideDrafts[item.override_key || ''] || item.active_target || '';
                        const promoteSelection = Boolean(decisionDrafts[item.review_key]?.promote_to_kb);
                        const recommendedTarget = item.active_target || item.candidate_targets?.[0]?.target || '';
                        return (
                          <>
                      <div className="flex items-start justify-between gap-4 mb-3">
                        <div>
                          <p className="text-xs font-bold text-gray-800">{item.source_table}</p>
                          <p className="text-[11px] text-gray-500 mt-1">{item.summary}</p>
                          <p className="text-[10px] text-gray-400 mt-1">Base target: {item.base_target || 'n/a'} {item.active_target ? `| current route: ${item.active_target}` : ''}</p>
                          {item.resolution_source && <p className="text-[10px] text-gray-400 mt-1">Resolution source: {item.resolution_source}</p>}
                          {(item.state || item.source || item.active_scope) && (
                            <p className="text-[10px] text-gray-400 mt-1">
                              {item.reviewer_state_label || item.state || 'candidate'} | {item.source || 'deterministic_compiler'} | {item.reviewer_scope_label || item.active_scope || 'none'}
                              {typeof item.confidence === 'number' ? ` | confidence ${Math.round(item.confidence * 100)}%` : ''}
                            </p>
                          )}
                        </div>
                        <span className="text-[10px] font-bold uppercase px-2 py-0.5 rounded-full bg-orange-100 text-orange-700">blocking</span>
                      </div>
                      <div className="grid grid-cols-1 lg:grid-cols-3 gap-3 mb-3">
                        <div className="rounded-xl border border-gray-100 bg-gray-50/80 p-3">
                          <p className="text-[10px] font-bold uppercase text-gray-400">Current active route</p>
                          <p className="text-[11px] text-gray-800 mt-1">{item.active_target || 'No active route yet'}</p>
                        </div>
                        <div className="rounded-xl border border-gray-100 bg-gray-50/80 p-3">
                          <p className="text-[10px] font-bold uppercase text-gray-400">Recommended route</p>
                          <p className="text-[11px] text-gray-800 mt-1">{recommendedTarget || 'No deterministic recommendation yet'}</p>
                        </div>
                        <div className="rounded-xl border border-orange-100 bg-orange-50 p-3">
                          <p className="text-[10px] font-bold uppercase text-orange-700">Selected for this review</p>
                          <p className="text-[11px] text-gray-800 mt-1">{selectedTarget || 'Select one target below'}</p>
                          <div className="mt-2">
                            <ReviewStateChip label={promoteSelection ? 'Reusable candidate' : 'Current file only'} tone={promoteSelection ? 'green' : 'orange'} />
                          </div>
                        </div>
                      </div>
                      <p className="text-[10px] font-bold uppercase text-gray-400 mb-2">Step 1. Select the target route</p>
                      <div className="grid grid-cols-1 lg:grid-cols-2 gap-3">
                        {item.candidate_targets?.map((candidate: any) => (
                          <div
                            key={candidate.target}
                            className={cn(
                              'rounded-xl p-3 border transition-colors',
                              selectedTarget === candidate.target ? 'bg-[#FFF0F3] border-[#F3C9D1] shadow-sm' : 'bg-orange-50 border-orange-100'
                            )}
                          >
                            <button
                              type="button"
                              onClick={() => stageRouteChoice(item, candidate.target, false)}
                              className="w-full text-left"
                            >
                              <div className="flex items-start justify-between gap-3">
                                <div className="flex items-start gap-3">
                                  <span
                                    className={cn(
                                      'mt-0.5 w-4 h-4 rounded-full border flex items-center justify-center',
                                      selectedTarget === candidate.target ? 'border-[#B5485D] bg-[#B5485D]' : 'border-orange-300 bg-white'
                                    )}
                                  >
                                    {selectedTarget === candidate.target ? <span className="w-1.5 h-1.5 rounded-full bg-white" /> : null}
                                  </span>
                                  <div>
                                    <p className="text-[11px] font-bold text-orange-800">{candidate.target}</p>
                                    <p className="text-[10px] text-orange-700 mt-1">mapped columns: {candidate.mapped_column_count}</p>
                                  </div>
                                </div>
                                <div className="flex flex-wrap justify-end gap-2">
                                  {item.active_target === candidate.target ? <ReviewStateChip label="Current route" tone="orange" /> : null}
                                  {selectedTarget === candidate.target ? <ReviewStateChip label="Selected" tone="rose" /> : null}
                                </div>
                              </div>
                              <p className="text-[10px] text-gray-500 mt-2">{candidate.columns?.join(', ')}</p>
                            </button>
                          </div>
                        ))}
                      </div>
                      <div className="mt-4 pt-4 border-t border-orange-100">
                        <p className="text-[10px] font-bold uppercase text-gray-400 mb-2">Step 2. Choose what happens with the selected route</p>
                        <div className="flex flex-wrap gap-2">
                          <ChoiceChip
                            label="Use selected route for this file"
                            description="Applies the chosen route now without publishing it globally."
                            active={!!selectedTarget && !promoteSelection}
                            recommended={selectedTarget === recommendedTarget}
                            onClick={() => selectedTarget && stageRouteChoice(item, selectedTarget, false)}
                            tone="rose"
                            disabled={!selectedTarget}
                          />
                          <ChoiceChip
                            label="Use selected route and submit reusable rule"
                            description="Keeps this route for the file and also stages it for reusable approval."
                            active={!!selectedTarget && promoteSelection}
                            onClick={() => selectedTarget && stageRouteChoice(item, selectedTarget, true)}
                            tone="green"
                            disabled={!selectedTarget}
                          />
                        </div>
                        {!selectedTarget ? (
                          <p className="text-[11px] text-gray-500 mt-3">Select one target route above before choosing whether it stays file-only or becomes reusable.</p>
                        ) : null}
                      </div>
                          </>
                        );
                      })()}
                    </div>
                  ))}
                </div>
              </div>
            )}

            <div className="card">
              <div className="flex items-start justify-between gap-4 mb-4">
                <div>
                  <h3 className="text-sm font-bold text-gray-800 flex items-center gap-2"><ClipboardCheck className="w-4 h-4 text-[#B5485D]" /> Blocking Review Decisions</h3>
                  <p className="text-[11px] text-gray-500 mt-1">Start here. These are the decisions that still hold back review readiness or trusted output. Use the quick actions first, then open advanced controls only if the default choice is not enough.</p>
                </div>
                <ReviewStateChip label={`${primaryReviewItems.length} blocking`} tone="rose" />
              </div>
              {primaryReviewItems.length === 0 ? (
                <p className="text-xs text-gray-400">No blocking review items remain. You can proceed to synthetic testing.</p>
              ) : (
                <div className="space-y-4">
                  {primaryReviewItems.map((item: any) => {
                    const decisionDraft = decisionDrafts[item.review_key] || {};
                    const overrideKey = decisionDraft.override_key || item.override_key || '';
                    const routeInfo = currentRouteForItem(item, routeResolutions);
                    const reviewerText = describeReviewItem(item, routeInfo);
                    const selectedDecision = summarizeRecommendationChoice(item, decisionDraft, overrideDrafts, resolutionTypeLookup);
                    return (
                      <div key={item.review_key} className="rounded-xl border border-gray-100 p-4 bg-white">
                        <div className="flex items-start justify-between gap-4 mb-3">
                          <div>
                            <p className="text-xs font-bold text-gray-800">{item.title || item.review_key}</p>
                            <p className="text-[11px] text-gray-500 mt-1">{item.summary}</p>
                            {item.source_span && <p className="text-[10px] text-gray-400 mt-1">Source: {item.source_span}</p>}
                            {(item.state || item.source || item.active_scope) && (
                              <p className="text-[10px] text-gray-400 mt-1">
                                {item.reviewer_state_label || item.state || 'review item'} | {item.source || 'deterministic_compiler'} | {item.reviewer_scope_label || item.active_scope || 'none'}
                                {typeof item.confidence === 'number' ? ` | confidence ${Math.round(item.confidence * 100)}%` : ''}
                              </p>
                            )}
                          </div>
                          <div className="flex gap-2">
                            <span className={cn('text-[10px] font-bold uppercase px-2 py-0.5 rounded-full', item.blocking ? 'bg-red-50 text-red-600' : 'bg-gray-100 text-gray-500')}>{item.blocking ? 'blocking' : 'review'}</span>
                            {item.severity && <span className={cn('text-[10px] font-bold uppercase px-2 py-0.5 rounded-full', item.severity === 'high' ? 'bg-orange-100 text-orange-700' : item.severity === 'medium' ? 'bg-blue-50 text-blue-600' : 'bg-gray-100 text-gray-500')}>{item.severity}</span>}
                          </div>
                        </div>

                        <div className="rounded-xl bg-[#FFF8F0] border border-[#E6D5C3] p-3 mb-3">
                          <p className="text-[10px] font-bold uppercase text-gray-400 mb-1">What this means</p>
                          <p className="text-[11px] text-gray-700">{reviewerText.what}</p>
                          <p className="text-[10px] font-bold uppercase text-gray-400 mt-3 mb-1">What you should decide</p>
                          <p className="text-[11px] text-gray-700">{reviewerText.ask}</p>
                          <p className="text-[10px] font-bold uppercase text-gray-400 mt-3 mb-1">Recommended path</p>
                          <p className="text-[11px] text-gray-700">{reviewerText.recommendation}</p>
                          {routeInfo?.resolvedTarget && (
                            <p className="text-[11px] text-gray-500 mt-3">
                              Current route: {routeInfo.resolvedTarget}
                              {routeInfo.routeResolution ? ` | selected by ${routeInfo.routeResolution}` : ''}
                            </p>
                          )}
                        </div>

                        {selectedDecision && (
                          <div className="rounded-xl bg-[#FFF0F3] border border-[#F3C9D1] p-3 mb-3">
                            <p className="text-[10px] font-bold uppercase text-[#B5485D]">Selected action</p>
                            <p className="text-xs text-gray-800 mt-1">{selectedDecision.label} | {selectedDecision.scope}</p>
                            <p className="text-[11px] text-gray-600 mt-1">{selectedDecision.effect}</p>
                            {selectedDecision.value && <p className="text-[11px] text-gray-700 mt-2 font-mono break-all">{selectedDecision.value}</p>}
                          </div>
                        )}

                        <div className="flex flex-wrap gap-2 mb-3">
                          {overrideKey && item.review_type !== 'dbx_optimization' && (
                            <button
                              onClick={() => stageDecisionShortcut(item, 'runtime_override')}
                              className="text-[10px] font-bold px-3 py-1.5 rounded-lg bg-[#FFF0F3] text-[#B5485D] border border-[#F3C9D1] hover:bg-[#FDE4EA]"
                            >
                              Apply to this file
                            </button>
                          )}
                          <button
                            onClick={() => stageDecisionShortcut(item, item.review_type === 'dbx_optimization' ? 'optimization_advisory' : 'governance_patch', { promoteToKb: item.review_type !== 'dbx_optimization' })}
                            className="text-[10px] font-bold px-3 py-1.5 rounded-lg bg-white text-gray-700 border border-gray-200 hover:bg-gray-50"
                          >
                            {item.review_type === 'dbx_optimization' ? 'Keep as tuning note' : 'Submit reusable rule'}
                          </button>
                          {!overrideKey && item.review_type === 'gap' && (
                            <button
                              onClick={() => stageDecisionShortcut(item, 'unsupported_field')}
                              className="text-[10px] font-bold px-3 py-1.5 rounded-lg bg-white text-gray-700 border border-gray-200 hover:bg-gray-50"
                            >
                              Mark unsupported
                            </button>
                          )}
                          <button
                            onClick={() => stageDecisionShortcut(item, 'reject_recommendation', { status: 'rejected' })}
                            className="text-[10px] font-bold px-3 py-1.5 rounded-lg bg-white text-gray-700 border border-gray-200 hover:bg-gray-50"
                          >
                            Reject recommendation
                          </button>
                        </div>

                        {item.recommendations?.length > 0 && (
                          <div className="flex gap-2 flex-wrap mb-3">
                            {item.recommendations.map((recommendation: any, index: number) => (
                              <button
                                key={`${item.review_key}-${index}`}
                                onClick={() => stageRecommendation(item, recommendation)}
                                className={cn(
                                  'text-[10px] font-bold px-3 py-1.5 rounded-lg border transition-colors',
                                  decisionDraft.recommendation_label === recommendation.label
                                    ? 'bg-[#B5485D] text-white border-[#B5485D]'
                                    : recommendation.override_key && recommendation.override_value
                                      ? 'bg-[#FFF0F3] text-[#B5485D] border-[#F3C9D1] hover:bg-[#FDE4EA]'
                                    : 'bg-white text-gray-700 border-gray-200 hover:bg-gray-50'
                                )}
                                title={recommendation.rationale}
                              >
                                {recommendation.label}
                              </button>
                            ))}
                          </div>
                        )}
                        {item.recommendations?.length > 0 && (
                          <p className="text-[10px] text-gray-500 mb-3">
                            Recommendation buttons can either change this file immediately or stage reusable governance metadata, depending on the selected action.
                          </p>
                        )}
                        {!overrideKey && (
                          <div className="mb-3 rounded-lg bg-gray-50 border border-gray-100 p-3">
                            <p className="text-[10px] font-bold uppercase text-gray-400 mb-1">No direct SQL override is available yet</p>
                            <p className="text-[11px] text-gray-600">
                              This item can still stage a reusable rule request, mark the field unsupported, or record a review note. The generated SQL will only change once a direct override value or a published governed rule exists.
                            </p>
                          </div>
                        )}

                        <details className="mt-3 rounded-lg border border-gray-100 bg-gray-50 p-3">
                          <summary className="text-[11px] font-bold text-gray-700 cursor-pointer">Advanced decision controls</summary>
                          <div className="mt-3 space-y-3">
                            {overrideKey && (
                              <div className="grid grid-cols-[220px,1fr] gap-3 items-center">
                                <div>
                                  <p className="text-[10px] font-bold uppercase text-gray-400">Override Key</p>
                                  <p className="text-xs font-mono text-gray-700 mt-1">{overrideKey}</p>
                                </div>
                                <input
                                  value={overrideDrafts[overrideKey] || ''}
                                  onChange={(event) => {
                                    const nextValue = event.target.value;
                                    setOverrideDrafts((prev) => ({ ...prev, [overrideKey]: nextValue }));
                                    setDecisionDrafts((prev) => ({
                                      ...prev,
                                      [item.review_key]: {
                                        ...prev[item.review_key],
                                        review_type: item.review_type,
                                        status: prev[item.review_key]?.status || 'accepted',
                                        resolution_type: prev[item.review_key]?.resolution_type || 'runtime_override',
                                        override_key: overrideKey,
                                        override_value: nextValue,
                                        promote_to_kb: prev[item.review_key]?.promote_to_kb || false,
                                        reviewer_notes: prev[item.review_key]?.reviewer_notes || '',
                                      },
                                    }));
                                  }}
                                  placeholder="Enter reviewed target column or route"
                                  className="w-full rounded-xl border border-gray-200 px-3 py-2 text-xs font-mono text-gray-700 focus:outline-none focus:ring-2 focus:ring-[#B5485D]/20"
                                />
                              </div>
                            )}

                            <div className="grid gap-3 md:grid-cols-[160px,220px,180px,1fr] items-center">
                              <select
                                value={decisionDraft.status || 'accepted'}
                                onChange={(event) => setDecisionDrafts((prev) => ({
                                  ...prev,
                                  [item.review_key]: {
                                    ...prev[item.review_key],
                                    review_type: item.review_type,
                                    status: event.target.value,
                                    resolution_type:
                                      event.target.value === 'rejected'
                                        ? 'reject_recommendation'
                                        : prev[item.review_key]?.resolution_type || 'runtime_override',
                                    override_key: overrideKey,
                                  },
                                }))}
                                className="rounded-xl border border-gray-200 px-3 py-2 text-xs text-gray-700 focus:outline-none focus:ring-2 focus:ring-[#B5485D]/20"
                              >
                                <option value="accepted">Accepted</option>
                                <option value="reviewed">Reviewed</option>
                                <option value="rejected">Rejected</option>
                              </select>
                              <select
                                value={decisionDraft.resolution_type || 'runtime_override'}
                                onChange={(event) => setDecisionDrafts((prev) => ({
                                  ...prev,
                                  [item.review_key]: {
                                    ...prev[item.review_key],
                                    review_type: item.review_type,
                                    status:
                                      event.target.value === 'reject_recommendation'
                                        ? 'rejected'
                                        : prev[item.review_key]?.status || 'accepted',
                                    resolution_type: event.target.value,
                                    override_key: overrideKey,
                                    promote_to_kb:
                                      event.target.value === 'governance_patch'
                                        ? true
                                        : prev[item.review_key]?.promote_to_kb || false,
                                  },
                                }))}
                                className="rounded-xl border border-gray-200 px-3 py-2 text-xs text-gray-700 focus:outline-none focus:ring-2 focus:ring-[#B5485D]/20"
                              >
                                {resolutionTypes.map((resolutionType: any) => (
                                  <option key={resolutionType.value} value={resolutionType.value}>
                                    {resolutionType.label}
                                  </option>
                                ))}
                              </select>
                              <label className="flex items-center gap-2 text-[11px] text-gray-600">
                                <input
                                  type="checkbox"
                                  checked={!!decisionDraft.promote_to_kb}
                                  onChange={(event) => setDecisionDrafts((prev) => ({
                                    ...prev,
                                    [item.review_key]: {
                                      ...prev[item.review_key],
                                      review_type: item.review_type,
                                      status: prev[item.review_key]?.status || 'accepted',
                                      resolution_type:
                                        event.target.checked
                                          ? 'governance_patch'
                                          : prev[item.review_key]?.resolution_type === 'governance_patch'
                                            ? 'runtime_override'
                                            : prev[item.review_key]?.resolution_type || 'runtime_override',
                                      override_key: overrideKey,
                                      promote_to_kb: event.target.checked,
                                    },
                                  }))}
                                />
                                Submit reusable rule
                              </label>
                              <input
                                value={decisionDraft.reviewer_notes || ''}
                                onChange={(event) => setDecisionDrafts((prev) => ({
                                  ...prev,
                                  [item.review_key]: {
                                    ...prev[item.review_key],
                                    review_type: item.review_type,
                                    status: prev[item.review_key]?.status || 'accepted',
                                    resolution_type:
                                      prev[item.review_key]?.resolution_type ||
                                      (event.target.value ? 'manual_review_note' : 'runtime_override'),
                                    override_key: overrideKey,
                                    reviewer_notes: event.target.value,
                                  },
                                }))}
                                placeholder="Reviewer notes or promotion rationale"
                                className="w-full rounded-xl border border-gray-200 px-3 py-2 text-xs text-gray-700 focus:outline-none focus:ring-2 focus:ring-[#B5485D]/20"
                              />
                            </div>
                            {decisionDraft.resolution_type && (
                              <div className="rounded-lg bg-white border border-gray-100 p-3">
                                <p className="text-[10px] font-bold uppercase text-gray-400 mb-1">Action meaning</p>
                                <p className="text-[11px] text-gray-700">{resolutionTypeLookup[decisionDraft.resolution_type]?.description || 'No description available.'}</p>
                                <p className="text-[11px] text-gray-500 mt-2">{summarizeDecisionEffect(decisionDraft.resolution_type)}</p>
                              </div>
                            )}
                          </div>
                        </details>
                      </div>
                    );
                  })}
                </div>
              )}
            </div>

            {secondaryReviewItems.length > 0 && (
              <details className="card">
                <summary className="text-sm font-bold text-gray-700 cursor-pointer">Additional non-blocking review items ({secondaryReviewItems.length})</summary>
                <p className="text-[11px] text-gray-500 mt-3">
                  These items are follow-up review work rather than immediate blockers. Showing the first {Math.min(12, secondaryReviewItems.length)} of {secondaryReviewItems.length} item(s) here.
                </p>
                <div className="mt-4 space-y-3">
                  {secondaryReviewItems.slice(0, 12).map((item: any) => (
                    <div key={item.review_key} className="rounded-xl border border-gray-100 bg-white p-3">
                      <p className="text-xs font-bold text-gray-800">{item.title || item.review_key}</p>
                      <p className="text-[11px] text-gray-500 mt-1">{item.summary}</p>
                      <p className="text-[10px] text-gray-400 mt-2">{item.reviewer_state_label || item.state || 'needs review'} | {item.reviewer_scope_label || item.active_scope || 'none'}</p>
                    </div>
                  ))}
                </div>
              </details>
            )}

            <details className="card">
              <summary className="text-sm font-bold text-gray-700 cursor-pointer">Advanced Details</summary>
              <div className="mt-4 space-y-4">
                <CodePane title="Converted Databricks SQL" code={conversion.converted_sql || ''} filename={`${selectedFile || 'converted'}.dbx.sql`} />
                <DecisionImpactCard value={decisionImpactSummary} />
                <ConversionWalkthroughCard value={conversionExplanation} />
                <RunTimelineCard items={conversionRunLog} />
                <ScenarioPlanCard title="Scenario Plan" value={scenarioPlan} />
                <MappingTraceCard items={mappingTraceSummary} />
                <MarkdownCard title="Full Rationalization Narrative" markdown={rationalizationMarkdown} />
                <PatchLayerCard patches={effectivePatches} />
                <ReviewDeltaCard value={reviewDeltaSummary} />
                <ActionPreviewCard items={displayActionPreview} />
                <TextListCard
                  title="Persisted Review Decisions"
                  tone="warning"
                  items={reviewDecisions.slice(0, 10).map((item: any) => ({
                    key: item.decision_id || item.review_key,
                    title: item.review_key,
                    meta: `${item.status} | ${(resolutionTypeLookup[item.resolution_type]?.label || item.resolution_type)} | ${item.scope}`,
                    body: item.reviewer_notes || item.recommendation_label || '',
                  }))}
                />
                <TextListCard
                  title="Consistency Findings"
                  tone="warning"
                  items={consistencyFindings.slice(0, 8).map((item: any) => ({
                    key: item.finding_id,
                    title: item.subject || item.finding_id,
                    meta: `${item.category} | ${item.state || item.status} | ${item.source || 'workbook_registry'} | confidence ${Math.round((item.confidence || 0) * 100)}%`,
                    body: item.impact || item.recommended_resolution || '',
                    lines: (item.conflicting_evidence || []).slice(0, 4).map((value: string) => `Evidence: ${value}`),
                  }))}
                />
                <TextListCard
                  title="AI Mapping Recommendations"
                  tone="warning"
                  items={mappingRecommendations.slice(0, 8).map((item: any) => ({
                    key: `${item.review_key}-${item.candidate_value}`,
                    title: item.candidate_label || item.review_key,
                    meta: `${item.recommendation_type} | confidence ${Math.round((item.confidence || 0) * 100)}% | ${item.source}`,
                    body: item.why || '',
                    lines: (item.evidence_refs || []).slice(0, 4).map((value: string) => `Evidence: ${value}`),
                  }))}
                />
                <TextListCard
                  title="Fragment Rewrite Suggestions"
                  tone="warning"
                  items={fragmentRewriteResults.slice(0, 6).map((item: any) => ({
                    key: item.fragment_id,
                    title: item.fragment_id,
                    meta: `${item.verdict} | confidence ${Math.round((item.confidence || 0) * 100)}% | ${item.source}`,
                    body: String(item.rewritten_sql || '').slice(0, 220),
                    lines: (item.assumptions || []).slice(0, 3).map((value: string) => `Assumption: ${value}`),
                  }))}
                />
                <TextListCard
                  title="Critic Findings"
                  tone="warning"
                  items={criticFindings.slice(0, 8).map((item: any) => ({
                    key: item.finding_id,
                    title: item.issue || item.finding_id,
                    meta: `${item.severity} | confidence ${Math.round((item.confidence || 0) * 100)}% | ${item.source}`,
                    body: item.recommended_action || '',
                    lines: (item.evidence || []).slice(0, 4).map((value: string) => `Evidence: ${value}`),
                  }))}
                />
              </div>
            </details>

            <div className="flex items-center justify-between gap-3">
              <div className="text-[11px] text-gray-500">Stage reviewer decisions here. File overrides rerun immediately. Reusable rules can also be published directly above when they are ready.</div>
              <div className="flex gap-3">
                <button onClick={() => setPhase('convert')} className="text-[10px] font-bold text-gray-500 hover:text-gray-700">View compiler output</button>
                <button
                  onClick={applyReviewDecisions}
                  disabled={stagedDecisionCount === 0}
                  className={cn('btn-primary shadow-lg', stagedDecisionCount === 0 && 'opacity-50 cursor-not-allowed')}
                >
                  Apply Decisions & Rerun <ArrowRight className="w-4 h-4" />
                </button>
                <button onClick={runTest} className="btn-primary shadow-lg">Run Synthetic Tests <ArrowRight className="w-4 h-4" /></button>
              </div>
            </div>
          </div>
        )}

        {!loading && phase === 'review' && !conversion && (
          <WorkflowPromptCard
            title={selectedFile ? 'Review queue is not available yet' : 'No file selected'}
            body={
              !selectedFile
                ? 'Upload or load a SQL file first.'
                : discovery
                  ? `Run conversion for ${selectedFile}. Review starts after compiler output is generated.`
                  : `Run discovery first, then conversion. Review depends on compiler output.`
            }
            actions={
              !selectedFile
                ? [{ label: 'Go to Upload', onClick: () => setPhase('upload') }]
                : discovery
                  ? [
                      { label: 'Run Compiler + AI Conversion', onClick: runConvert },
                      { label: 'Open Discovery', onClick: () => setPhase('discover'), tone: 'secondary' },
                    ]
                  : [
                      { label: 'Build Discovery Dossier', onClick: runDiscover },
                      { label: 'Back to Upload', onClick: () => setPhase('upload'), tone: 'secondary' },
                    ]
            }
          />
        )}

        {!loading && phase === 'test' && testResult && (
          <div className="space-y-6">
            <QuerySummaryCard summary={querySummary} />
            <RunSummaryCard items={testRunLog} title="Validation Completed" />
            <ValidationSummaryCard summary={validationSummary} />
            <AutoAppliedMappingsCard items={autoAppliedRecommendations} />
            <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
              <div className="card text-center">
                <p className={cn('text-3xl font-black', testResult.comparison?.match ? 'text-green-600' : 'text-red-600')}>{testResult.comparison?.match ? 'PASS' : 'FAIL'}</p>
                <p className="text-[10px] text-gray-500 font-bold uppercase mt-1">Synthetic Verdict</p>
              </div>
              <div className="card text-center">
                <p className="text-3xl font-black text-[#B5485D]">{testResult.comparison?.checks?.length || 0}</p>
                <p className="text-[10px] text-gray-500 font-bold uppercase mt-1">Checks</p>
              </div>
              <div className="card text-center">
                <p className="text-3xl font-black text-[#B5485D]">{Math.round(conversion?.quality_score?.total_score || 0)}%</p>
                <p className="text-[10px] text-gray-500 font-bold uppercase mt-1">Updated Score</p>
              </div>
              <div className="card text-center">
                <p className="text-3xl font-black text-[#B5485D]">{testResult.scenario_plan?.scenario_count || 0}</p>
                <p className="text-[10px] text-gray-500 font-bold uppercase mt-1">Scenarios</p>
              </div>
            </div>

            <div className="grid grid-cols-2 gap-4">
              <ScenarioPlanCard title="Scenario Plan Used For Testing" value={testResult.scenario_plan || {}} />
              <TextListCard
                title="Review Queue Snapshot"
                tone="warning"
                items={(conversion?.review_queue || []).slice(0, 8).map((item: any) => ({
                  key: item.review_key,
                  title: item.title || item.review_key,
                  meta: `${item.review_type} | ${item.severity} | ${item.blocking ? 'blocking' : 'review'}`,
                  body: item.summary || '',
                }))}
              />
            </div>

            <DecisionImpactCard value={decisionImpactSummary} />
            <ConversionWalkthroughCard value={conversionExplanation} />

            <div className="card">
              <h3 className="text-sm font-bold text-gray-800 mb-2">Execution Diff</h3>
              <div className="space-y-2">
                {testResult.comparison?.checks?.map((check: any, index: number) => (
                  <div key={index} className="flex items-center gap-2 py-1 border-b border-gray-50 last:border-b-0">
                    <span className={cn('text-xs font-bold', check.pass ? 'text-green-600' : 'text-red-600')}>{check.pass ? 'PASS' : 'FAIL'}</span>
                    <span className="text-xs text-gray-700 flex-1">{check.name}</span>
                    <span className="text-[10px] text-gray-400">DDM: {check.legacy}</span>
                    <span className="text-[10px] text-gray-400">USDH: {check.converted}</span>
                  </div>
                ))}
              </div>
              {(testResult.comparison?.first_failing_slice || testResult.comparison?.likely_root_cause) && (
                <div className="mt-4 rounded-xl bg-orange-50 border border-orange-100 p-3">
                  <p className="text-[10px] font-bold uppercase text-orange-700">Triage</p>
                  <p className="text-xs text-orange-800 mt-1">First failing slice: {testResult.comparison?.first_failing_slice || 'n/a'}</p>
                  <p className="text-xs text-orange-800">Likely root cause: {testResult.comparison?.likely_root_cause || 'n/a'}</p>
                </div>
              )}
            </div>

            <TextListCard
              title="AI Test Triage Recommendation"
              tone="warning"
              items={Object.keys(triageRecommendation || {}).length ? [{
                key: 'triage',
                title: triageRecommendation.likely_root_cause || 'No triage summary',
                meta: `${triageRecommendation.recommended_fix_type || 'n/a'} | confidence ${Math.round((triageRecommendation.confidence || 0) * 100)}% | ${triageRecommendation.source || 'unknown'}`,
                lines: [
                  ...(triageRecommendation.suspect_rules || []).slice(0, 4).map((item: string) => `Rule: ${item}`),
                  ...(triageRecommendation.suspect_sql_spans || []).slice(0, 4).map((item: string) => `SQL span: ${item}`),
                ],
              }] : []}
            />

            <details className="card">
              <summary className="text-sm font-bold text-gray-700 cursor-pointer">Advanced Details</summary>
              <div className="mt-4 space-y-4">
                <RunTimelineCard items={testRunLog} title="Validation Timeline" />
                <PatchLayerCard patches={effectivePatches} />
                <ReviewDeltaCard value={reviewDeltaSummary} />
                <MappingTraceCard items={mappingTraceSummary} />
                <MarkdownCard title="Full Rationalization Narrative" markdown={report?.rationalization_markdown || rationalizationMarkdown} />
                <div className="grid grid-cols-2 gap-4">
                  <JsonPanel title="Legacy Execution Result" value={testResult.legacy_result || {}} />
                  <JsonPanel title="Converted Execution Result" value={testResult.converted_result || {}} tone="success" />
                </div>
                {report && <JsonPanel title="Full Report Payload" value={report} />}
              </div>
            </details>
          </div>
        )}

        {!loading && phase === 'test' && !testResult && (
          <WorkflowPromptCard
            title={selectedFile ? 'Synthetic validation has not been run yet' : 'No file selected'}
            body={
              !selectedFile
                ? 'Upload or load a SQL file first.'
                : conversion
                  ? `Run synthetic validation for ${selectedFile} after reviewing the conversion output.`
                  : `Run discovery and conversion before synthetic validation.`
            }
            actions={
              !selectedFile
                ? [{ label: 'Go to Upload', onClick: () => setPhase('upload') }]
                : conversion
                  ? [
                      { label: 'Run Synthetic Tests', onClick: runTest },
                      { label: 'Open Review', onClick: () => setPhase('review'), tone: 'secondary' },
                    ]
                  : discovery
                    ? [
                        { label: 'Run Compiler + AI Conversion', onClick: runConvert },
                        { label: 'Open Discovery', onClick: () => setPhase('discover'), tone: 'secondary' },
                      ]
                    : [
                        { label: 'Build Discovery Dossier', onClick: runDiscover },
                        { label: 'Back to Upload', onClick: () => setPhase('upload'), tone: 'secondary' },
                      ]
            }
          />
        )}
      </div>
    </div>
  );
};
