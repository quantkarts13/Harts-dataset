import React, { useEffect, useState } from 'react';
import { BrowserRouter, Route, Routes } from 'react-router-dom';
import { DashboardLayout } from './layouts/DashboardLayout';
import { AgentActivityPage } from './pages/AgentActivityPage';
import { CampaignAnalysisPage } from './pages/CampaignAnalysisPage';
import { CampaignPerformancePage } from './pages/CampaignPerformancePage';
import { DashboardPage } from './pages/DashboardPage';
import { EvaluationPage } from './pages/EvaluationPage';
import { ExperimentAnalysisPage } from './pages/ExperimentAnalysisPage';
import { LandingPage } from './pages/LandingPage';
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

  const withLayout = (node) => <DashboardLayout health={health}>{node}</DashboardLayout>;

  return (
    <BrowserRouter>
      <Routes>
        <Route path="/" element={<LandingPage />} />
        <Route path="/dashboard" element={withLayout(<DashboardPage health={health} onRefreshHealth={refreshHealth} />)} />
        <Route path="/analysis" element={withLayout(<CampaignAnalysisPage />)} />
        <Route path="/activity" element={withLayout(<AgentActivityPage />)} />
        <Route path="/performance" element={withLayout(<CampaignPerformancePage />)} />
        <Route path="/experiments" element={withLayout(<ExperimentAnalysisPage />)} />
        <Route path="/evaluation" element={withLayout(<EvaluationPage />)} />
        <Route path="/settings" element={withLayout(<SettingsPage onRefreshHealth={refreshHealth} />)} />
      </Routes>
    </BrowserRouter>
  );
}
