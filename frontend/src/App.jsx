import React, { useEffect, useState } from 'react';
import { BrowserRouter, Route, Routes } from 'react-router-dom';
import { DashboardLayout } from './layouts/DashboardLayout';
import { AgentActivityPage } from './pages/AgentActivityPage';
import { CampaignAnalysisPage } from './pages/CampaignAnalysisPage';
import { CampaignPerformancePage } from './pages/CampaignPerformancePage';
import { DashboardPage } from './pages/DashboardPage';
import { EvaluationPage } from './pages/EvaluationPage';
import { ExperimentAnalysisPage } from './pages/ExperimentAnalysisPage';
import { SettingsPage } from './pages/SettingsPage';
import { api } from './services/api';

export default function App() {
  const [health, setHealth] = useState(null);

  async function refreshHealth() {
    try {
      const res = await api.health();
      setHealth(res);
    } catch {
      setHealth({ status: 'offline', operating_mode: 'free_hosted_deterministic' });
    }
  }

  useEffect(() => {
    refreshHealth();
  }, []);

  return (
    <BrowserRouter>
      <DashboardLayout health={health}>
        <Routes>
          <Route path="/" element={<DashboardPage health={health} onRefreshHealth={refreshHealth} />} />
          <Route path="/analysis" element={<CampaignAnalysisPage />} />
          <Route path="/activity" element={<AgentActivityPage />} />
          <Route path="/performance" element={<CampaignPerformancePage />} />
          <Route path="/experiments" element={<ExperimentAnalysisPage />} />
          <Route path="/evaluation" element={<EvaluationPage />} />
          <Route path="/settings" element={<SettingsPage onRefreshHealth={refreshHealth} />} />
        </Routes>
      </DashboardLayout>
    </BrowserRouter>
  );
}
