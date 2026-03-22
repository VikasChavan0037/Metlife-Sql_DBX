import { useEffect, useState } from 'react';
import { AlertTriangle, FileText } from 'lucide-react';
import { api, cn } from '../lib/utils';

export const BatchDashboard = () => {
  const [batch, setBatch] = useState<any>(null);

  useEffect(() => {
    api('/api/batch/status').then(setBatch);
  }, []);

  if (!batch) {
    return <div className="p-8 text-center text-gray-400">Loading...</div>;
  }

  const total = batch.total || 0;
  const tested = batch.tested || 0;
  const pct = total > 0 ? Math.round((tested / total) * 100) : 0;

  return (
    <div className="p-8 space-y-6">
      <div>
        <h2 className="text-2xl font-bold text-gray-900 mb-1">Batch Dashboard</h2>
        <p className="text-sm text-gray-500">Track quality, blockers, and prompt-family usage across the corpus.</p>
      </div>

      <div className="grid grid-cols-5 gap-4">
        {[
          { label: 'Total Files', val: total, color: 'text-gray-700' },
          { label: 'Discovered', val: batch.discovered, color: 'text-blue-600' },
          { label: 'Converted', val: batch.converted, color: 'text-green-600' },
          { label: 'Tested', val: tested, color: 'text-purple-600' },
          { label: 'Review Items', val: (batch.files || []).reduce((sum: number, item: any) => sum + (item.review_queue_count || 0), 0), color: 'text-orange-600' },
        ].map((stat) => (
          <div key={stat.label} className="card text-center">
            <p className={cn('text-3xl font-black', stat.color)}>{stat.val}</p>
            <p className="text-[10px] text-gray-500 font-bold uppercase mt-1">{stat.label}</p>
          </div>
        ))}
      </div>

      <div className="card">
        <div className="flex items-center justify-between mb-2">
          <span className="text-sm font-bold text-gray-800">Overall Progress</span>
          <span className="text-sm font-bold text-[#B5485D]">{pct}%</span>
        </div>
        <div className="w-full h-2 bg-gray-100 rounded-full overflow-hidden">
          <div className="h-full bg-gradient-to-r from-[#B5485D] to-[#E8732A] rounded-full transition-all" style={{ width: `${pct}%` }} />
        </div>
      </div>

      <div className="grid grid-cols-2 gap-6">
        <div className="card">
          <h3 className="text-sm font-bold text-gray-800 mb-3">Top Blocking Gaps</h3>
          {batch.top_blockers?.length ? (
            <div className="space-y-2">
              {batch.top_blockers.map((item: any) => (
                <div key={item.name} className="flex items-center justify-between text-xs">
                  <span className="text-gray-600 flex items-center gap-2"><AlertTriangle className="w-3 h-3 text-[#B5485D]" />{item.name}</span>
                  <span className="font-bold text-[#B5485D]">{item.count}</span>
                </div>
              ))}
            </div>
          ) : (
            <p className="text-xs text-gray-400">No blocking gap data yet.</p>
          )}
        </div>

        <div className="card">
          <h3 className="text-sm font-bold text-gray-800 mb-3">Prompt Families</h3>
          {batch.prompt_families?.length ? (
            <div className="space-y-2">
              {batch.prompt_families.map((item: any) => (
                <div key={item.name} className="flex items-center justify-between text-xs">
                  <span className="text-gray-600">{item.name}</span>
                  <span className="font-bold text-[#E8732A]">{item.count}</span>
                </div>
              ))}
            </div>
          ) : (
            <p className="text-xs text-gray-400">No prompt family telemetry yet.</p>
          )}
        </div>
      </div>

      {batch.files?.length > 0 && (
        <div className="card">
          <h3 className="text-sm font-bold text-gray-800 mb-3">All Files</h3>
          <table className="w-full text-left">
            <thead>
              <tr className="text-[10px] font-black uppercase text-gray-400 border-b border-gray-50">
                <th className="pb-3">File</th>
                <th className="pb-3">Status</th>
                <th className="pb-3">Prompt Family</th>
                <th className="pb-3 text-right">Score</th>
                <th className="pb-3 text-right">Test</th>
                <th className="pb-3 text-right">Gaps</th>
                <th className="pb-3 text-right">Review</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-gray-50">
              {batch.files.map((file: any) => (
                <tr key={file.filename} className="hover:bg-gray-50/50">
                  <td className="py-3 flex items-center gap-2"><FileText className="w-3 h-3 text-[#B5485D]" /><span className="text-xs font-bold text-gray-700">{file.filename}</span></td>
                  <td className="py-3"><span className={cn('text-[10px] font-bold uppercase px-2 py-0.5 rounded-full',
                    file.status === 'pending' && 'bg-gray-100 text-gray-500',
                    file.status === 'discovered' && 'bg-blue-50 text-blue-600',
                    file.status === 'converted' && 'bg-green-50 text-green-600',
                    file.status === 'tested' && 'bg-purple-50 text-purple-600',
                    file.status === 'reported' && 'bg-[#FFF0F3] text-[#B5485D]',
                  )}>{file.status}</span></td>
                  <td className="py-3 text-xs text-gray-500">{file.prompt_family || '-'}</td>
                  <td className="py-3 text-right text-xs font-bold text-gray-600">{file.accuracy != null ? `${file.accuracy}%` : '-'}</td>
                  <td className="py-3 text-right text-xs font-bold text-gray-600">{file.test_pass == null ? '-' : file.test_pass ? 'PASS' : 'FAIL'}</td>
                  <td className="py-3 text-right text-xs font-bold text-gray-600">{file.gap_count ?? 0}</td>
                  <td className="py-3 text-right text-xs font-bold text-orange-700">{file.review_queue_count ?? 0}{file.blocking_review_count ? ` / ${file.blocking_review_count} blocking` : ''}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
};
