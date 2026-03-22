import { Database, ArrowRight, Cloud, Zap } from 'lucide-react';
import type { Module } from './Shell';

export const HeroDashboard = ({ onNavigate }: { onNavigate: (m: Module) => void }) => (
  <div className="flex flex-col items-center justify-center min-h-[calc(100vh-56px)] px-8">
    <div className="text-center max-w-2xl">
      <div className="mb-8 flex flex-col items-center">
        <div className="w-24 h-24 rounded-3xl flex items-center justify-center bg-gradient-to-br from-[#B5485D] to-[#E8732A] shadow-2xl mb-6">
          <Database className="w-12 h-12 text-white" />
        </div>
      </div>

      <h1 className="text-5xl font-black text-[#1A1A2E] leading-tight mb-4 tracking-tighter">
        SQL<span className="text-[#B5485D]">Migrate</span>
      </h1>
      <p className="text-lg text-gray-500 max-w-xl mx-auto mb-8 leading-relaxed font-medium">
        AI-powered migration engine to convert legacy DB2 SQL queries to Databricks SQL with full rationalization reporting.
      </p>
      <p className="text-sm text-gray-400 mb-10">
        Go from upload to validated migration in <span className="text-[#B5485D] font-semibold">minutes instead of weeks</span>.
        Powered by GPT-4o, knowledge base mapping, and mock data verification.
      </p>

      <div className="flex items-center justify-center gap-4 mb-10">
        <div className="flex items-center gap-2.5 px-5 py-3 border border-[#E6D5C3] rounded-xl bg-white shadow-sm">
          <Database className="w-5 h-5 text-gray-400" />
          <span className="text-sm font-semibold text-gray-700">Legacy DB2</span>
        </div>
        <ArrowRight className="w-5 h-5 text-gray-300" />
        <button onClick={() => onNavigate('upload')} className="flex items-center gap-2.5 px-5 py-3 bg-[#B5485D] text-white rounded-xl shadow-md hover:bg-[#9A3D50] transition-colors cursor-pointer">
          <Zap className="w-5 h-5" />
          <span className="text-sm font-bold">AI Migration Engine</span>
        </button>
        <ArrowRight className="w-5 h-5 text-gray-300" />
        <div className="flex items-center gap-2.5 px-5 py-3 border border-[#E6D5C3] rounded-xl bg-white shadow-sm">
          <Cloud className="w-5 h-5 text-gray-400" />
          <span className="text-sm font-semibold text-gray-700">Databricks SQL</span>
        </div>
      </div>

      <div className="grid grid-cols-4 gap-4 max-w-lg mx-auto">
        {[
          { label: 'Upload', desc: 'SQL files + KB', step: 1 },
          { label: 'Discover', desc: 'Analyze complexity', step: 2 },
          { label: 'Convert', desc: 'GPT-4o transform', step: 3 },
          { label: 'Test', desc: 'Mock validation', step: 4 },
        ].map(s => (
          <div key={s.step} className="text-center">
            <div className="w-10 h-10 rounded-full bg-gradient-to-br from-[#B5485D] to-[#E8732A] flex items-center justify-center text-white text-sm font-bold mx-auto mb-2 shadow-lg">{s.step}</div>
            <p className="text-xs font-bold text-gray-800">{s.label}</p>
            <p className="text-[10px] text-gray-400">{s.desc}</p>
          </div>
        ))}
      </div>
    </div>
  </div>
);
