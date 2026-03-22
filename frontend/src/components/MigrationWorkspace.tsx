import { useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  ArrowLeftRight,
  ArrowRight,
  CheckCircle2,
  ClipboardCheck,
  Database,
  FlaskConical,
  Loader2,
  Search,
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
}

const formatLabel = (value: string) => value.replace(/_/g, ' ').replace(/\b\w/g, (char) => char.toUpperCase());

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
    <div className="card border-blue-200 bg-blue-50/20">
      <div className="flex items-start justify-between gap-4 mb-3">
        <div>
          <h3 className="text-sm font-bold text-blue-800">Databricks Optimization Advisory</h3>
          <p className="text-[11px] text-blue-700 mt-1">Optimization findings are reviewable and persist as metadata patches. They do not change compiled SQL.</p>
        </div>
        <span className="text-[10px] font-bold uppercase px-2 py-0.5 rounded-full bg-blue-100 text-blue-700">advisory only</span>
      </div>
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 mb-3">
        {[
          { label: 'Findings', value: findings.length },
          { label: 'Accepted', value: patches.length },
          { label: 'Pending Governance', value: pendingGovernance },
          { label: 'Published', value: published },
        ].map((item) => (
          <div key={item.label} className="rounded-xl bg-white border border-blue-100 p-3 text-center">
            <p className="text-xl font-black text-blue-700">{item.value}</p>
            <p className="text-[10px] font-bold uppercase text-gray-500 mt-1">{item.label}</p>
          </div>
        ))}
      </div>
      {patches.length > 0 && (
        <div className="space-y-2">
          {patches.slice(0, 4).map((item) => (
            <div key={item.review_key || item.key} className="rounded-xl bg-white border border-blue-100 p-3">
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
            <div key={item.finding_id} className="rounded-xl bg-white border border-blue-100 p-3">
              <p className="text-xs font-bold text-gray-800">{item.finding_id}</p>
              <p className="text-[11px] text-gray-500 mt-1">{item.category} | {item.severity} | {item.source}</p>
              {item.issue && <p className="text-[11px] text-gray-700 mt-2">{item.issue}</p>}
              {item.recommendation && <p className="text-[11px] text-blue-700 mt-2">{item.recommendation}</p>}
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
      <p className="text-[11px] text-orange-700 mb-3">Scenario count: {value?.scenario_count || scenarios.length}</p>
      <div className="space-y-3">
        {scenarios.slice(0, 8).map((item: any) => (
          <div key={item.code} className="rounded-xl border border-orange-100 bg-white p-3">
            <p className="text-xs font-bold text-gray-800">{item.label || item.code}</p>
            {item.reason && <p className="text-[11px] text-gray-700 mt-2">{item.reason}</p>}
            {item.evidence && <p className="text-[11px] text-gray-700 mt-2">{item.evidence}</p>}
            {item.required_tables?.length ? <p className="text-[11px] text-gray-500 mt-2">Tables: {item.required_tables.slice(0, 6).join(', ')}</p> : null}
          </div>
        ))}
      </div>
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

const AgentTelemetryCard = ({ runs }: { runs: any[] }) => {
  if (!runs.length) return null;
  return (
    <TextListCard
      title="Agent Telemetry"
      items={runs.slice(0, 10).map((item: any) => ({
        key: `${item.agent_name}-${item.started_at}`,
        title: item.agent_name,
        meta: `${item.status} | ${item.model} | attempts ${item.attempt_count || 0}`,
        lines: [
          `Prompt version: ${item.prompt_version || 'n/a'}`,
          `Tokens: ${item.token_usage?.total_tokens ?? 0}`,
          `Duration: ${item.duration_ms ?? 0} ms`,
          item.notes ? `Notes: ${item.notes}` : '',
        ].filter(Boolean),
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
    setLoading(true);
    const response = await api(`/api/discover/${encodeURIComponent(selectedFile)}`, { method: 'POST' });
    setDiscovery(response.discovery);
    hydrateReviewArtifacts(response.discovery);
    setConversion(null);
    setTestResult(null);
    setReport(null);
    setPhase('discover');
    await refreshFiles();
    setLoading(false);
  };

  const runConvert = async () => {
    if (!selectedFile) return;
    setLoading(true);
    const response = await api(`/api/convert/${encodeURIComponent(selectedFile)}`, { method: 'POST' });
    setConversion(response.result);
    hydrateReviewArtifacts(response.result);
    setReport(response.report);
    setTestResult(null);
    setPhase('convert');
    await refreshFiles();
    setLoading(false);
  };

  const runTest = async () => {
    if (!selectedFile) return;
    setLoading(true);
    const response = await api(`/api/test/${encodeURIComponent(selectedFile)}`, { method: 'POST' });
    setTestResult(response.test);
    setReport(response.report);
    setPhase('test');
    await refreshFiles();
    setLoading(false);
  };

  const applyReviewDecisions = async () => {
    if (!selectedFile) return;
    const decisions = Object.entries(decisionDrafts)
      .map(([reviewKey, draft]: [string, any]) => materializeDecision(reviewKey, draft, reviewQueue.find((item: any) => item.review_key === reviewKey)))
      .filter(shouldPersistDecision);
    if (!decisions.length) return;
    setLoading(true);
    await api(`/api/reviews/${encodeURIComponent(selectedFile)}`, {
      method: 'POST',
      body: JSON.stringify({ decisions }),
    });
    const response = await api(`/api/convert/${encodeURIComponent(selectedFile)}`, { method: 'POST' });
    setConversion(response.result);
    hydrateReviewArtifacts(response.result);
    setReport(response.report);
    setPhase('review');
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
        reviewer_notes: prev[reviewItem.review_key]?.reviewer_notes || '',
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
  const agentRuns = useMemo(() => conversion?.agent_runs || discovery?.agent_runs || [], [conversion, discovery]);
  const scenarioPlan = useMemo(() => conversion?.scenario_plan || discovery?.scenario_plan || {}, [conversion, discovery]);
  const triageRecommendation = useMemo(() => testResult?.triage_recommendation || {}, [testResult]);
  const decisionImpactSummary = useMemo(() => testResult?.decision_impact_summary || conversion?.decision_impact_summary || {}, [testResult, conversion]);
  const reviewDeltaSummary = useMemo(() => conversion?.review_delta_summary || {}, [conversion]);
  const effectivePatches = useMemo(() => conversion?.effective_patches || [], [conversion]);
  const dbxOptimizationFindings = useMemo(() => conversion?.dbx_optimization_findings || [], [conversion]);
  const optimizationPatchDetails = useMemo(
    () => (effectivePatches || []).filter((item: any) => item.rule_type === 'dbx_optimization').map(parseOptimizationPatch),
    [effectivePatches]
  );
  const testAgentRuns = useMemo(() => testResult?.agent_runs || agentRuns, [testResult, agentRuns]);
  const blockingReviewCount = reviewQueue.filter((item: any) => item.blocking).length;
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
  const resolutionTypes = settings?.review_resolution_types || [
    { value: 'runtime_override', label: 'Runtime override' },
    { value: 'governance_patch', label: 'Governance patch' },
    { value: 'unsupported_field', label: 'Unsupported field' },
    { value: 'optimization_advisory', label: 'Optimization advisory' },
    { value: 'manual_review_note', label: 'Manual review note' },
    { value: 'reject_recommendation', label: 'Reject recommendation' },
  ];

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

      <div className="flex-1 overflow-y-auto p-8">
        {loading && (
          <div className="flex items-center justify-center min-h-[40vh]">
            <div className="text-center">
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
            <JsonPanel title="Detected Migration Patterns" value={discovery.detected_patterns || []} />
            <div className="grid grid-cols-2 gap-4">
              <JsonPanel title="Physical Tables and CTE Graph" value={{ tables: discovery.tables, ctes: discovery.ctes }} />
              <JsonPanel title="Scenario Plan" value={scenarioPlan} tone="warning" />
            </div>
            {patternRecommendations.length > 0 && <JsonPanel title="AI Pattern Recommendations" value={patternRecommendations} tone="warning" />}
            {agentRuns.length > 0 && <JsonPanel title="Agent Telemetry" value={agentRuns} />}
            {discovery.multi_target_reviews?.length > 0 && <JsonPanel title="Multi-target Review Queue" value={discovery.multi_target_reviews} tone="warning" />}
            {consistencyFindings.length > 0 && <JsonPanel title="Consistency Findings" value={consistencyFindings} tone="warning" />}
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
            <div className="flex justify-end">
              <button onClick={runConvert} className="btn-primary shadow-lg">Run Compiler + AI Conversion <ArrowRight className="w-4 h-4" /></button>
            </div>
          </div>
        )}

        {!loading && phase === 'convert' && conversion && (
          <div className="space-y-6">
            <div className="grid grid-cols-4 gap-4">
              <div className="card text-center">
                <p className="text-3xl font-black text-[#B5485D]">{Math.round(conversion.quality_score?.total_score || 0)}%</p>
                <p className="text-[10px] text-gray-500 font-bold uppercase mt-1">Benchmark Score</p>
              </div>
              <div className="card text-center">
                <p className={cn('text-3xl font-black', conversion.quality_score?.review_ready ? 'text-green-600' : 'text-orange-600')}>{conversion.quality_score?.review_ready ? 'YES' : 'NO'}</p>
                <p className="text-[10px] text-gray-500 font-bold uppercase mt-1">Review Ready</p>
              </div>
              <div className="card text-center">
                <p className="text-3xl font-black text-[#B5485D]">{conversion.gap_items?.length || 0}</p>
                <p className="text-[10px] text-gray-500 font-bold uppercase mt-1">Gap Items</p>
              </div>
              <div className="card text-center">
                <p className="text-3xl font-black text-[#B5485D]">{conversion.review_queue?.length || 0}</p>
                <p className="text-[10px] text-gray-500 font-bold uppercase mt-1">Review Queue</p>
              </div>
            </div>
            <div className="grid grid-cols-2 gap-4">
              <JsonPanel title="Converted Databricks SQL" value={conversion.converted_sql} tone="success" />
              <JsonPanel title="Run Metadata" value={conversion.run_metadata || {}} />
            </div>
            <div className="flex justify-end gap-3">
              <button onClick={() => setPhase('review')} className="btn-primary shadow-lg">Open Review Queue <ArrowRight className="w-4 h-4" /></button>
            </div>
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
            <div className="grid grid-cols-8 gap-4">
              <div className="card text-center">
                <p className="text-3xl font-black text-[#B5485D]">{reviewQueue.length}</p>
                <p className="text-[10px] text-gray-500 font-bold uppercase mt-1">Review Items</p>
              </div>
              <div className="card text-center">
                <p className="text-3xl font-black text-orange-600">{blockingReviewCount}</p>
                <p className="text-[10px] text-gray-500 font-bold uppercase mt-1">Blocking Items</p>
              </div>
              <div className="card text-center">
                <p className="text-3xl font-black text-[#B5485D]">{multiTargetReviews.length}</p>
                <p className="text-[10px] text-gray-500 font-bold uppercase mt-1">Multi-target Routes</p>
              </div>
              <div className="card text-center">
                <p className="text-3xl font-black text-green-600">{stagedDecisionCount}</p>
                <p className="text-[10px] text-gray-500 font-bold uppercase mt-1">Staged Decisions</p>
              </div>
              <div className="card text-center">
                <p className="text-3xl font-black text-orange-600">{consistencyFindings.length}</p>
                <p className="text-[10px] text-gray-500 font-bold uppercase mt-1">Consistency Findings</p>
              </div>
              <div className="card text-center">
                <p className="text-3xl font-black text-blue-600">{mappingRecommendations.length}</p>
                <p className="text-[10px] text-gray-500 font-bold uppercase mt-1">AI Mapping Recs</p>
              </div>
              <div className="card text-center">
                <p className="text-3xl font-black text-blue-600">{criticFindings.length}</p>
                <p className="text-[10px] text-gray-500 font-bold uppercase mt-1">Critic Findings</p>
              </div>
              <div className="card text-center">
                <p className="text-3xl font-black text-blue-600">{fragmentRewriteResults.length}</p>
                <p className="text-[10px] text-gray-500 font-bold uppercase mt-1">Fragment Rewrites</p>
              </div>
              <div className="card text-center">
                <p className="text-3xl font-black text-blue-600">{agentRuns.length}</p>
                <p className="text-[10px] text-gray-500 font-bold uppercase mt-1">Agent Runs</p>
              </div>
            </div>

            <div className="grid grid-cols-2 gap-4">
              <JsonPanel title="Converted SQL" value={conversion.converted_sql} tone="success" />
              <ScenarioPlanCard title="Scenario Plan" value={scenarioPlan} />
            </div>

            <DecisionImpactCard value={decisionImpactSummary} />
            <OptimizationAdvisoryCard findings={dbxOptimizationFindings} patches={optimizationPatchDetails} decisions={reviewDecisions} />
            <PatchLayerCard patches={effectivePatches} />
            <ReviewDeltaCard value={reviewDeltaSummary} />
            <TextListCard
              title="Persisted Review Decisions"
              tone="warning"
              items={reviewDecisions.slice(0, 10).map((item: any) => ({
                key: item.decision_id || item.review_key,
                title: item.review_key,
                meta: `${item.status} | ${item.resolution_type} | ${item.scope}`,
                body: item.reviewer_notes || item.recommendation_label || '',
              }))}
            />
            <TextListCard
              title="Consistency Findings"
              tone="warning"
              items={consistencyFindings.slice(0, 8).map((item: any) => ({
                key: item.finding_id,
                title: item.subject || item.finding_id,
                meta: `${item.category} | ${item.severity} | ${item.status}`,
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
            <AgentTelemetryCard runs={agentRuns} />

            {multiTargetReviews.length > 0 && (
              <div className="card border-orange-200 bg-orange-50/20">
                <h3 className="text-sm font-bold text-orange-700 mb-4 flex items-center gap-2"><AlertTriangle className="w-4 h-4" /> Multi-target Route Reviews</h3>
                <div className="space-y-4">
                  {multiTargetReviews.map((item: any) => (
                    <div key={item.review_key} className="rounded-xl border border-orange-100 bg-white p-4">
                      <div className="flex items-start justify-between gap-4 mb-3">
                        <div>
                          <p className="text-xs font-bold text-gray-800">{item.source_table}</p>
                          <p className="text-[11px] text-gray-500 mt-1">{item.summary}</p>
                          <p className="text-[10px] text-gray-400 mt-1">Base target: {item.base_target || 'n/a'} {item.active_target ? `| active: ${item.active_target}` : ''}</p>
                          {item.resolution_source && <p className="text-[10px] text-gray-400 mt-1">Resolution source: {item.resolution_source}</p>}
                        </div>
                        <span className="text-[10px] font-bold uppercase px-2 py-0.5 rounded-full bg-orange-100 text-orange-700">blocking</span>
                      </div>
                      <div className="grid grid-cols-2 gap-3">
                        {item.candidate_targets?.map((candidate: any) => (
                          <div key={candidate.target} className="rounded-lg bg-orange-50 p-3 border border-orange-100">
                            <p className="text-[11px] font-bold text-orange-800">{candidate.target}</p>
                            <p className="text-[10px] text-orange-700 mt-1">mapped columns: {candidate.mapped_column_count}</p>
                            <p className="text-[10px] text-gray-500 mt-2">{candidate.columns?.join(', ')}</p>
                            <button
                              onClick={() => stageRecommendation(item, { label: `Route to ${candidate.target}`, override_key: item.override_key, override_value: candidate.target })}
                              className="mt-3 text-[10px] font-bold px-3 py-1.5 rounded-lg bg-white border border-orange-200 text-orange-700 hover:bg-orange-100"
                            >
                              Stage route decision
                            </button>
                          </div>
                        ))}
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}

            <div className="card">
              <h3 className="text-sm font-bold text-gray-800 mb-4 flex items-center gap-2"><ClipboardCheck className="w-4 h-4 text-[#B5485D]" /> Review Queue</h3>
              {reviewQueue.length === 0 ? (
                <p className="text-xs text-gray-400">No review items. The conversion can proceed to synthetic testing.</p>
              ) : (
                <div className="space-y-4">
                  {reviewQueue.map((item: any) => {
                    const decisionDraft = decisionDrafts[item.review_key] || {};
                    const overrideKey = decisionDraft.override_key || item.override_key || '';
                    return (
                      <div key={item.review_key} className="rounded-xl border border-gray-100 p-4 bg-white">
                        <div className="flex items-start justify-between gap-4 mb-3">
                          <div>
                            <p className="text-xs font-bold text-gray-800">{item.title || item.review_key}</p>
                            <p className="text-[11px] text-gray-500 mt-1">{item.summary}</p>
                            {item.source_span && <p className="text-[10px] text-gray-400 mt-1">Source: {item.source_span}</p>}
                          </div>
                          <div className="flex gap-2">
                            <span className={cn('text-[10px] font-bold uppercase px-2 py-0.5 rounded-full', item.blocking ? 'bg-red-50 text-red-600' : 'bg-gray-100 text-gray-500')}>{item.blocking ? 'blocking' : 'review'}</span>
                            {item.severity && <span className={cn('text-[10px] font-bold uppercase px-2 py-0.5 rounded-full', item.severity === 'high' ? 'bg-orange-100 text-orange-700' : item.severity === 'medium' ? 'bg-blue-50 text-blue-600' : 'bg-gray-100 text-gray-500')}>{item.severity}</span>}
                          </div>
                        </div>

                        {item.recommendations?.length > 0 && (
                          <div className="flex gap-2 flex-wrap mb-3">
                            {item.recommendations.map((recommendation: any, index: number) => (
                              <button
                                key={`${item.review_key}-${index}`}
                                onClick={() => stageRecommendation(item, recommendation)}
                                disabled={!recommendation.override_key || !recommendation.override_value}
                                className={cn('text-[10px] font-bold px-3 py-1.5 rounded-lg border transition-colors', recommendation.override_key && recommendation.override_value ? 'bg-[#FFF0F3] text-[#B5485D] border-[#F3C9D1] hover:bg-[#FDE4EA]' : 'bg-gray-50 text-gray-500 border-gray-200 cursor-default')}
                                title={recommendation.rationale}
                              >
                                {recommendation.label}
                              </button>
                            ))}
                          </div>
                        )}

                        {overrideKey && (
                          <div className="grid grid-cols-[220px,1fr] gap-3 items-center mb-3">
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
                            Submit to governance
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
                      </div>
                    );
                  })}
                </div>
              )}
            </div>

            <div className="flex items-center justify-between gap-3">
              <div className="text-[11px] text-gray-500">Stage reviewer decisions here. File overrides rerun immediately; governance submissions stay pending until published in Admin Settings.</div>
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
            <div className="grid grid-cols-5 gap-4">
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
              <div className="card text-center">
                <p className="text-3xl font-black text-blue-600">{testAgentRuns.length}</p>
                <p className="text-[10px] text-gray-500 font-bold uppercase mt-1">Agent Runs</p>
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
            <OptimizationAdvisoryCard findings={dbxOptimizationFindings} patches={optimizationPatchDetails} decisions={reviewDecisions} />
            <PatchLayerCard patches={effectivePatches} />
            <ReviewDeltaCard value={reviewDeltaSummary} />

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
            <AgentTelemetryCard runs={testAgentRuns} />

            <div className="grid grid-cols-2 gap-4">
              <JsonPanel title="Legacy Execution Result" value={testResult.legacy_result || {}} />
              <JsonPanel title="Converted Execution Result" value={testResult.converted_result || {}} tone="success" />
            </div>

            {report && <JsonPanel title="Final Rationalization Report" value={report} />}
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
