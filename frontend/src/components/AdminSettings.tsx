import { useEffect, useState } from 'react';
import { AlertTriangle, Cpu, Key } from 'lucide-react';
import { useMemo } from 'react';
import { api, cn } from '../lib/utils';

const parseOptimizationPayload = (item: any) => {
  let payload: any = {};
  try {
    payload = item?.override_value ? JSON.parse(item.override_value) : {};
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
    recommendation: payload.recommendation || item?.recommendation_label || '',
    confidence: payload.confidence,
  };
};

const TextListSection = ({ title, items, emptyText, tone = 'default' }: { title: string; items: Array<{ key: string; title: string; meta?: string; body?: string }>; emptyText?: string; tone?: 'default' | 'warning' | 'success' }) => (
  <div className="card">
    <h3 className={cn('text-sm font-bold mb-3', tone === 'warning' ? 'text-orange-800' : tone === 'success' ? 'text-green-800' : 'text-gray-800')}>{title}</h3>
    {!items.length ? (
      <p className="text-[11px] text-gray-500">{emptyText || 'No items.'}</p>
    ) : (
      <div className="space-y-3">
        {items.map((item) => (
          <div key={item.key} className="rounded-xl border border-gray-100 bg-white p-3">
            <p className="text-xs font-bold text-gray-800">{item.title}</p>
            {item.meta && <p className="text-[11px] text-gray-500 mt-1">{item.meta}</p>}
            {item.body && <p className="text-[11px] text-gray-700 mt-2">{item.body}</p>}
          </div>
        ))}
      </div>
    )}
  </div>
);

const AgentConfigTable = ({ config }: { config: Record<string, any> }) => {
  const rows = Object.entries(config || {});
  if (!rows.length) {
    return <p className="text-[11px] text-gray-500">No agent configuration available.</p>;
  }

  return (
    <div className="overflow-auto rounded-xl border border-gray-100 bg-white">
      <table className="min-w-full text-left text-[11px] text-gray-600">
        <thead className="bg-gray-50 text-[10px] font-bold uppercase text-gray-400">
          <tr>
            <th className="px-3 py-2">Agent</th>
            <th className="px-3 py-2">Status</th>
            <th className="px-3 py-2">Model</th>
            <th className="px-3 py-2">Temp</th>
            <th className="px-3 py-2">Retries</th>
            <th className="px-3 py-2">Additional Settings</th>
          </tr>
        </thead>
        <tbody>
          {rows.map(([agentName, agentConfig]: [string, any]) => {
            const extraSettings = Object.entries(agentConfig || {})
              .filter(([key]) => !['model', 'temperature', 'enabled', 'max_retries'].includes(key))
              .map(([key, value]) => `${key}: ${String(value)}`)
              .join(' | ');

            return (
              <tr key={agentName} className="border-t border-gray-100 align-top">
                <td className="px-3 py-3 font-bold text-gray-800">{agentName}</td>
                <td className="px-3 py-3">
                  <span className={cn('inline-flex rounded-full px-2 py-0.5 text-[10px] font-bold uppercase', agentConfig?.enabled ? 'bg-green-100 text-green-700' : 'bg-gray-100 text-gray-500')}>
                    {agentConfig?.enabled ? 'enabled' : 'disabled'}
                  </span>
                </td>
                <td className="px-3 py-3">{agentConfig?.model || 'n/a'}</td>
                <td className="px-3 py-3">{agentConfig?.temperature ?? 'n/a'}</td>
                <td className="px-3 py-3">{agentConfig?.max_retries ?? 0}</td>
                <td className="px-3 py-3 text-gray-500">{extraSettings || 'No additional settings'}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
};

export const AdminSettings = () => {
  const [settings, setSettings] = useState<any>(null);
  const [registry, setRegistry] = useState<any>(null);
  const [governance, setGovernance] = useState<any>(null);
  const [model, setModel] = useState('gpt-4o');
  const [temp, setTemp] = useState(0.1);
  const [saved, setSaved] = useState(false);
  const [optimizationCategoryFilter, setOptimizationCategoryFilter] = useState('all');
  const [optimizationSeverityFilter, setOptimizationSeverityFilter] = useState('all');
  const [optimizationSourceFilter, setOptimizationSourceFilter] = useState('all');

  const refreshAdmin = async () => {
    const [settingsResponse, registryResponse, governanceResponse] = await Promise.all([
      api('/api/settings'),
      api('/api/kb/registry').catch(() => ({ registry: null })),
      api('/api/governance').catch(() => ({ summary: {}, pending_candidates: [], pending_optimization_candidates: [], published_rules: [], published_optimization_notes: [], dbx_optimization_registry: { notes: [] } })),
    ]);
    setSettings(settingsResponse);
    setModel(settingsResponse.model);
    setTemp(settingsResponse.temperature);
    setRegistry(registryResponse.registry);
    setGovernance(governanceResponse);
  };

  useEffect(() => {
    refreshAdmin();
  }, []);

  const saveModel = async () => {
    await api('/api/settings/model', {
      method: 'POST',
      body: JSON.stringify({ model, temperature: temp }),
    });
    await refreshAdmin();
    setSaved(true);
    setTimeout(() => setSaved(false), 2000);
  };

  const applyGovernanceAction = async (decisionId: string, action: 'publish' | 'reject') => {
    await api('/api/governance/actions', {
      method: 'POST',
      body: JSON.stringify({ actions: [{ decision_id: decisionId, action }] }),
    });
    await refreshAdmin();
  };

  const optimizationPending = useMemo(
    () => (governance?.pending_optimization_candidates || []).map(parseOptimizationPayload),
    [governance]
  );
  const optimizationPublished = useMemo(
    () => (governance?.published_optimization_notes || governance?.dbx_optimization_registry?.notes || []).map(parseOptimizationPayload),
    [governance]
  );
  const optimizationRegistry = useMemo(() => [...optimizationPending, ...optimizationPublished], [optimizationPending, optimizationPublished]);
  const optimizationFilterOptions = useMemo(() => ({
    categories: Array.from(new Set(optimizationRegistry.map((item: any) => item.category).filter(Boolean))).sort(),
    severities: Array.from(new Set(optimizationRegistry.map((item: any) => item.severity).filter(Boolean))).sort(),
    sources: Array.from(new Set(optimizationRegistry.map((item: any) => item.source).filter(Boolean))).sort(),
  }), [optimizationRegistry]);
  const filteredOptimizationPending = useMemo(
    () => optimizationPending.filter((item: any) =>
      (optimizationCategoryFilter === 'all' || item.category === optimizationCategoryFilter) &&
      (optimizationSeverityFilter === 'all' || item.severity === optimizationSeverityFilter) &&
      (optimizationSourceFilter === 'all' || item.source === optimizationSourceFilter)
    ),
    [optimizationPending, optimizationCategoryFilter, optimizationSeverityFilter, optimizationSourceFilter]
  );
  const filteredOptimizationPublished = useMemo(
    () => optimizationPublished.filter((item: any) =>
      (optimizationCategoryFilter === 'all' || item.category === optimizationCategoryFilter) &&
      (optimizationSeverityFilter === 'all' || item.severity === optimizationSeverityFilter) &&
      (optimizationSourceFilter === 'all' || item.source === optimizationSourceFilter)
    ),
    [optimizationPublished, optimizationCategoryFilter, optimizationSeverityFilter, optimizationSourceFilter]
  );

  return (
    <div className="p-8 space-y-6">
      <div>
        <h2 className="text-2xl font-bold text-gray-900 mb-1">Admin & Settings</h2>
        <p className="text-sm text-gray-500">Manage model configuration and inspect platform readiness signals.</p>
      </div>

      <div className="card">
        <h3 className="text-sm font-bold text-gray-800 mb-4 flex items-center gap-2">
          <Cpu className="w-4 h-4 text-[#B5485D]" /> Model Configuration
        </h3>
        <div className="space-y-4">
          <div>
            <label className="block text-xs font-semibold text-gray-600 mb-1">Model</label>
            <select value={model} onChange={(event) => setModel(event.target.value)} className="w-full px-4 py-2.5 border border-[#E6D5C3] rounded-lg text-sm focus:outline-none focus:border-[#B5485D] bg-white">
              <option value="gpt-4o">GPT-4o</option>
              <option value="gpt-4o-mini">GPT-4o-mini</option>
              <option value="gpt-4.1">GPT-4.1</option>
            </select>
          </div>
          <div>
            <label className="block text-xs font-semibold text-gray-600 mb-1">Temperature: {temp}</label>
            <input type="range" min="0" max="1" step="0.05" value={temp} onChange={(event) => setTemp(parseFloat(event.target.value))} className="w-full" />
            <p className="text-[10px] text-gray-400 mt-1">Keep this low for deterministic migration behavior.</p>
          </div>
          <div className="flex items-center gap-3">
            <button onClick={saveModel} className="btn-primary">Save Configuration</button>
            {saved && <span className="text-xs text-green-600 font-bold">Saved.</span>}
          </div>
        </div>
      </div>

      <div className="card">
        <h3 className="text-sm font-bold text-gray-800 mb-4 flex items-center gap-2">
          <Cpu className="w-4 h-4 text-[#B5485D]" /> Agent Configuration
        </h3>
        <AgentConfigTable config={settings?.agent_config || {}} />
      </div>

      <div className="grid grid-cols-2 gap-6">
        <div className="card">
          <h3 className="text-sm font-bold text-gray-800 mb-3 flex items-center gap-2">
            <Key className="w-4 h-4 text-[#B5485D]" /> API Key Status
          </h3>
          <div className="flex items-center gap-3">
            <div className={cn('w-3 h-3 rounded-full', settings?.api_key_set ? 'bg-green-500' : 'bg-red-500')} />
            <span className="text-xs font-bold text-gray-600">{settings?.api_key_set ? 'API key is configured via .env' : 'No API key found'}</span>
          </div>
        </div>

        <div className="card">
          <h3 className="text-sm font-bold text-gray-800 mb-3 flex items-center gap-2">
            <AlertTriangle className="w-4 h-4 text-[#B5485D]" /> Knowledge Base Health
          </h3>
          <div className="space-y-2 text-xs text-gray-600">
            <div className="flex items-center justify-between">
              <span>Workbook valid</span>
              <span className={cn('font-bold', settings?.kb_valid ? 'text-green-600' : 'text-red-600')}>{settings?.kb_valid ? 'Yes' : 'No'}</span>
            </div>
            <div className="flex items-center justify-between">
              <span>Warnings</span>
              <span className="font-bold text-[#B5485D]">{settings?.kb_warning_count ?? 0}</span>
            </div>
            <div className="flex items-center justify-between">
              <span>Mapping conflicts</span>
              <span className="font-bold text-[#B5485D]">{settings?.kb_conflict_count ?? 0}</span>
            </div>
            <div className="flex items-center justify-between">
              <span>Target entities</span>
              <span className="font-bold text-[#B5485D]">{settings?.kb_registry_counts?.target_entities ?? 0}</span>
            </div>
            <div className="flex items-center justify-between">
              <span>Join paths</span>
              <span className="font-bold text-[#B5485D]">{settings?.kb_registry_counts?.join_paths ?? 0}</span>
            </div>
            <div className="flex items-center justify-between">
              <span>Consistency findings</span>
              <span className="font-bold text-[#B5485D]">{settings?.kb_registry_counts?.consistency_findings ?? 0}</span>
            </div>
            <div className="flex items-center justify-between">
              <span>Pending governance</span>
              <span className="font-bold text-orange-600">{settings?.review_store?.pending_governance ?? 0}</span>
            </div>
            <div className="flex items-center justify-between">
              <span>Published rules</span>
              <span className="font-bold text-green-600">{settings?.review_store?.published_rules ?? 0}</span>
            </div>
            <div className="flex items-center justify-between">
              <span>Pending optimization governance</span>
              <span className="font-bold text-orange-600">{settings?.review_store?.pending_optimization_governance ?? 0}</span>
            </div>
            <div className="flex items-center justify-between">
              <span>Published optimization notes</span>
              <span className="font-bold text-blue-600">{settings?.review_store?.published_optimization_notes ?? 0}</span>
            </div>
          </div>
        </div>
      </div>

      <div className="grid grid-cols-3 gap-6">
        <div className="card">
          <h3 className="text-sm font-bold text-gray-800 mb-3">Pending Governance</h3>
          {governance?.pending_candidates?.length ? (
            <div className="space-y-3">
              {governance.pending_candidates.slice(0, 8).map((item: any) => (
                <div key={item.decision_id} className="rounded-xl border border-orange-100 bg-orange-50/40 p-3">
                  <p className="text-xs font-bold text-gray-800">{item.review_key}</p>
                  <p className="text-[11px] text-gray-500 mt-1">{item.rule_type}</p>
                  {item.recommendation_label && <p className="text-[11px] text-gray-600 mt-1">{item.recommendation_label}</p>}
                  <div className="flex gap-2 mt-3">
                    <button onClick={() => applyGovernanceAction(item.decision_id, 'publish')} className="text-[10px] font-bold px-3 py-1.5 rounded-lg bg-green-50 text-green-700 border border-green-200 hover:bg-green-100">Publish</button>
                    <button onClick={() => applyGovernanceAction(item.decision_id, 'reject')} className="text-[10px] font-bold px-3 py-1.5 rounded-lg bg-gray-50 text-gray-600 border border-gray-200 hover:bg-gray-100">Reject</button>
                  </div>
                </div>
              ))}
            </div>
          ) : (
            <p className="text-[11px] text-gray-500">No pending governance candidates.</p>
          )}
        </div>

        <div className="card">
          <h3 className="text-sm font-bold text-gray-800 mb-3">Published Governed Rules</h3>
          {(governance?.published_rules || []).length ? (
            <div className="space-y-3 max-h-[320px] overflow-auto">
              {(governance?.published_rules || []).slice(0, 12).map((item: any) => (
                <div key={item.decision_id || item.review_key} className="rounded-xl border border-green-100 bg-green-50/40 p-3">
                  <p className="text-xs font-bold text-gray-800">{item.review_key}</p>
                  <p className="text-[11px] text-gray-500 mt-1">{item.rule_type} | {item.resolution_type} | {item.scope}</p>
                  {(item.recommendation_label || item.reviewer_notes) && <p className="text-[11px] text-gray-700 mt-2">{item.recommendation_label || item.reviewer_notes}</p>}
                </div>
              ))}
            </div>
          ) : (
            <p className="text-[11px] text-gray-500">No published governed rules.</p>
          )}
        </div>

        <div className="card">
          <h3 className="text-sm font-bold text-gray-800 mb-3">Optimization Registry</h3>
          {(governance?.pending_optimization_candidates?.length || governance?.published_optimization_notes?.length) ? (
            <div className="space-y-4">
              <div className="grid grid-cols-3 gap-3">
                <div className="rounded-xl border border-blue-100 bg-blue-50/40 p-3 text-center">
                  <p className="text-2xl font-black text-blue-700">{optimizationPending.length}</p>
                  <p className="text-[10px] font-bold uppercase text-gray-500 mt-1">Pending</p>
                </div>
                <div className="rounded-xl border border-blue-100 bg-blue-50/40 p-3 text-center">
                  <p className="text-2xl font-black text-blue-700">{optimizationPublished.length}</p>
                  <p className="text-[10px] font-bold uppercase text-gray-500 mt-1">Published</p>
                </div>
                <div className="rounded-xl border border-blue-100 bg-blue-50/40 p-3 text-center">
                  <p className="text-2xl font-black text-blue-700">{filteredOptimizationPending.length + filteredOptimizationPublished.length}</p>
                  <p className="text-[10px] font-bold uppercase text-gray-500 mt-1">Filtered</p>
                </div>
              </div>
              <div className="grid grid-cols-3 gap-3">
                <select value={optimizationCategoryFilter} onChange={(event) => setOptimizationCategoryFilter(event.target.value)} className="rounded-xl border border-gray-200 px-3 py-2 text-xs text-gray-700 focus:outline-none focus:ring-2 focus:ring-[#B5485D]/20">
                  <option value="all">All categories</option>
                  {optimizationFilterOptions.categories.map((item: string) => <option key={item} value={item}>{item}</option>)}
                </select>
                <select value={optimizationSeverityFilter} onChange={(event) => setOptimizationSeverityFilter(event.target.value)} className="rounded-xl border border-gray-200 px-3 py-2 text-xs text-gray-700 focus:outline-none focus:ring-2 focus:ring-[#B5485D]/20">
                  <option value="all">All severities</option>
                  {optimizationFilterOptions.severities.map((item: string) => <option key={item} value={item}>{item}</option>)}
                </select>
                <select value={optimizationSourceFilter} onChange={(event) => setOptimizationSourceFilter(event.target.value)} className="rounded-xl border border-gray-200 px-3 py-2 text-xs text-gray-700 focus:outline-none focus:ring-2 focus:ring-[#B5485D]/20">
                  <option value="all">All sources</option>
                  {optimizationFilterOptions.sources.map((item: string) => <option key={item} value={item}>{item}</option>)}
                </select>
              </div>
              <div>
                <p className="text-[10px] font-bold uppercase text-gray-400 mb-2">Pending Optimization Governance</p>
                {filteredOptimizationPending.length ? (
                  <div className="space-y-3">
                    {filteredOptimizationPending.slice(0, 6).map((item: any) => (
                      <div key={item.decision_id} className="rounded-xl border border-blue-100 bg-blue-50/40 p-3">
                        <div className="flex items-start justify-between gap-3">
                          <div>
                            <p className="text-xs font-bold text-gray-800">{item.finding_id}</p>
                            <p className="text-[11px] text-gray-500 mt-1">{item.category} | {item.severity} | {item.source}</p>
                            {item.issue && <p className="text-[11px] text-gray-600 mt-1">{item.issue}</p>}
                          </div>
                          <span className="text-[10px] font-bold uppercase px-2 py-0.5 rounded-full bg-blue-100 text-blue-700">pending</span>
                        </div>
                        {item.recommendation && <p className="text-[11px] text-gray-600 mt-2">{item.recommendation}</p>}
                        <div className="flex gap-2 mt-3">
                          <button onClick={() => applyGovernanceAction(item.decision_id, 'publish')} className="text-[10px] font-bold px-3 py-1.5 rounded-lg bg-green-50 text-green-700 border border-green-200 hover:bg-green-100">Publish</button>
                          <button onClick={() => applyGovernanceAction(item.decision_id, 'reject')} className="text-[10px] font-bold px-3 py-1.5 rounded-lg bg-gray-50 text-gray-600 border border-gray-200 hover:bg-gray-100">Reject</button>
                        </div>
                      </div>
                    ))}
                  </div>
                ) : (
                  <p className="text-[11px] text-gray-500">No pending optimization candidates for the current filter.</p>
                )}
              </div>
              <div>
                <p className="text-[10px] font-bold uppercase text-gray-400 mb-2">Published Optimization Notes</p>
                {filteredOptimizationPublished.length ? (
                  <div className="space-y-3 max-h-[320px] overflow-auto">
                    {filteredOptimizationPublished.slice(0, 10).map((item: any) => (
                      <div key={item.decision_id || item.review_key} className="rounded-xl border border-blue-100 bg-white p-3">
                        <div className="flex items-start justify-between gap-3">
                          <div>
                            <p className="text-xs font-bold text-gray-800">{item.finding_id}</p>
                            <p className="text-[11px] text-gray-500 mt-1">{item.category} | {item.severity} | {item.source}</p>
                            {item.issue && <p className="text-[11px] text-gray-600 mt-1">{item.issue}</p>}
                          </div>
                          <span className="text-[10px] font-bold uppercase px-2 py-0.5 rounded-full bg-green-100 text-green-700">published</span>
                        </div>
                        {item.recommendation && <p className="text-[11px] text-gray-600 mt-2">{item.recommendation}</p>}
                      </div>
                    ))}
                  </div>
                ) : (
                  <p className="text-[11px] text-gray-500">No published optimization notes for the current filter.</p>
                )}
              </div>
            </div>
          ) : (
            <p className="text-[11px] text-gray-500">No optimization notes have been published yet.</p>
          )}
        </div>
      </div>

      <div className="grid grid-cols-3 gap-6">
        <div className="card">
          <h3 className="text-sm font-bold text-gray-800 mb-3">Target Entity Registry</h3>
          <p className="text-3xl font-black text-[#B5485D]">{registry?.target_entities?.length ?? 0}</p>
          <p className="text-[11px] text-gray-500 mt-2">Bootstrapped canonical targets, related targets, and history variants derived from the workbook.</p>
        </div>
        <div className="card">
          <h3 className="text-sm font-bold text-gray-800 mb-3">Join Path Registry</h3>
          <p className="text-3xl font-black text-[#B5485D]">{registry?.join_paths?.length ?? 0}</p>
          <p className="text-[11px] text-gray-500 mt-2">Governable join-path candidates derived from the workbook join sheet and target registry.</p>
        </div>
        <div className="card">
          <h3 className="text-sm font-bold text-gray-800 mb-3">Consistency Findings</h3>
          <p className="text-3xl font-black text-orange-600">{registry?.consistency_findings?.length ?? 0}</p>
          <p className="text-[11px] text-gray-500 mt-2">Conflicts and multi-target ambiguities the governance workflow should review and publish.</p>
        </div>
      </div>

      {registry && (
        <div className="grid grid-cols-3 gap-6">
          <TextListSection
            title="Entity Candidates"
            items={(registry.target_entities || []).slice(0, 6).map((item: any) => ({
              key: item.entity_id,
              title: item.entity_id,
              meta: `${item.source_ddm_table} -> ${item.canonical_usdh_table} | confidence ${Math.round((item.confidence || 0) * 100)}%`,
              body: `Equivalent tables: ${(item.equivalent_usdh_tables || []).slice(0, 4).join(', ') || 'n/a'}`,
            }))}
            emptyText="No entity candidates."
          />
          <TextListSection
            title="Join Path Candidates"
            items={(registry.join_paths || []).slice(0, 6).map((item: any) => ({
              key: item.path_id,
              title: item.path_id,
              meta: `${item.from_entity_id} -> ${item.to_entity_id} | ${item.cardinality || 'cardinality n/a'}`,
              body: item.join_condition_sql || '',
            }))}
            emptyText="No join path candidates."
          />
          <TextListSection
            title="Consistency Findings"
            tone="warning"
            items={(registry.consistency_findings || []).slice(0, 6).map((item: any) => ({
              key: item.finding_id,
              title: item.subject || item.finding_id,
              meta: `${item.category} | ${item.severity}`,
              body: item.impact || item.recommended_resolution || '',
            }))}
            emptyText="No consistency findings."
          />
        </div>
      )}
    </div>
  );
};
