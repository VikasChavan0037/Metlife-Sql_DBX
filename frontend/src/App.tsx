import { useState } from 'react';
import { Header, Sidebar, type Module } from './components/Shell';
import { HeroDashboard } from './components/HeroDashboard';
import { MigrationWorkspace } from './components/MigrationWorkspace';
import { BatchDashboard } from './components/BatchDashboard';
import { AdminSettings } from './components/AdminSettings';

export default function App() {
  const [activeModule, setActiveModule] = useState<Module>('home');

  return (
    <div className="min-h-screen flex flex-col bg-[#FFF8F0] text-gray-900 font-sans">
      <Header onNavigate={setActiveModule} />
      <div className="flex flex-1">
        <Sidebar active={activeModule} onNavigate={setActiveModule} />
        <main className="flex-1 overflow-y-auto">
          {activeModule === 'home' && <HeroDashboard onNavigate={setActiveModule} />}
          {(activeModule === 'upload' || activeModule === 'workspace') && <MigrationWorkspace />}
          {activeModule === 'batch' && <BatchDashboard />}
          {activeModule === 'admin' && <AdminSettings />}
        </main>
      </div>
    </div>
  );
}
