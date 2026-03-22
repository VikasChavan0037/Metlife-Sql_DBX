import { ArrowLeftRight, BarChart3, Database, Settings, Upload, User } from 'lucide-react';
import { cn } from '../lib/utils';

export type Module = 'home' | 'upload' | 'workspace' | 'batch' | 'admin';

export const Header = ({ onNavigate }: { onNavigate: (m: 'home') => void }) => (
  <header className="h-14 border-b border-[#E6D5C3] bg-white flex items-center px-5 sticky top-0 z-50">
    <button onClick={() => onNavigate('home')} className="flex items-center gap-3 hover:opacity-80 transition-opacity cursor-pointer border-none bg-transparent p-0">
      <div className="w-8 h-8 rounded-lg flex items-center justify-center bg-gradient-to-br from-[#B5485D] to-[#E8732A]">
        <Database className="w-4 h-4 text-white" />
      </div>
      <span className="text-[15px] font-bold tracking-tight">
        <span className="text-[#B5485D]">SQL</span><span className="text-[#E8732A]">Migrate</span>
      </span>
    </button>
    <div className="ml-auto flex items-center gap-2 text-[10px] text-gray-400">
      <span className="px-2 py-1 bg-[#FFF0F3] text-[#B5485D] font-bold rounded-full">Factspan</span>
    </div>
  </header>
);

export const Sidebar = ({ active, onNavigate }: { active: Module; onNavigate: (m: Module) => void }) => {
  const items: { id: Module; label: string; icon: typeof Upload }[] = [
    { id: 'upload', label: 'UPLOAD & CONFIGURE', icon: Upload },
    { id: 'workspace', label: 'MIGRATION WORKSPACE', icon: ArrowLeftRight },
    { id: 'batch', label: 'BATCH DASHBOARD', icon: BarChart3 },
    { id: 'admin', label: 'ADMIN & SETTINGS', icon: Settings },
  ];

  return (
    <aside className="w-[220px] min-w-[220px] border-r border-[#E6D5C3] bg-white flex flex-col h-[calc(100vh-56px)] sticky top-14">
      <nav className="flex-1 py-4 px-3 space-y-1">
        {items.map((item) => (
          <button
            key={item.id}
            onClick={() => onNavigate(item.id)}
            className={cn(
              'w-full flex items-center gap-2.5 px-3 py-2.5 rounded-lg text-[11px] font-bold uppercase tracking-wider transition-colors text-left',
              active === item.id
                ? 'bg-[#FFF0F3] text-[#B5485D]'
                : 'text-gray-500 hover:bg-gray-50 hover:text-gray-700'
            )}
          >
            <item.icon className="w-4 h-4 flex-shrink-0" />
            {item.label}
          </button>
        ))}
      </nav>
      <div className="border-t border-[#E6D5C3] p-4 flex items-center gap-3">
        <div className="w-8 h-8 rounded-full bg-[#FFF0F3] flex items-center justify-center">
          <User className="w-4 h-4 text-[#B5485D]" />
        </div>
        <div>
          <p className="text-xs font-semibold text-gray-800">Migration User</p>
          <p className="text-[10px] text-gray-400">DB2 to Databricks</p>
        </div>
      </div>
    </aside>
  );
};
