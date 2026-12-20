import React from 'react';
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { AuthProvider, useAuth } from './contexts/AuthContext';
import { ToastProvider } from './components/ui/ToastProvider';
import { SaaSLayout } from './components/layout/SaaSLayout';
import { LandingPage } from './pages/public/LandingPage';
import {
  AboutPublicPage,
  ContactPublicPage,
  FeaturesPublicPage,
  HowItWorksPublicPage,
  LegalPublicPage,
  PricingPublicPage,
} from './pages/public/PublicInfoPages';
import {
  ForgotPasswordPage,
  LoginPage,
  RegisterPage,
  ResetPasswordPage,
  VerifyEmailPage,
} from './pages/auth/AuthPages';
import { DashboardPage } from './pages/dashboard/DashboardPage';
import { AssistantPage } from './pages/agent/AssistantPage';
import { AgentTasksPage } from './pages/agent/AgentTasksPage';
import { CampaignsPage } from './pages/campaigns/CampaignsPage';
import { CampaignDetailPage } from './pages/campaigns/CampaignDetailPage';
import { CreativesPage } from './pages/creatives/CreativesPage';
import { EvidencePage } from './pages/evidence/EvidencePage';
import { ExperimentsPage } from './pages/experiments/ExperimentsPage';
import { AnalyticsReportsPage } from './pages/analytics/AnalyticsReportsPage';
import { TeamPage } from './pages/settings/TeamPage';
import { BillingPage } from './pages/billing/BillingPage';
import { SettingsPage } from './pages/settings/SettingsPage';
import { HartsOverviewPage } from './pages/harts/HartsOverviewPage';
import { HartsSourcesPage } from './pages/harts/HartsSourcesPage';
import { HartsExplorerPage } from './pages/harts/HartsExplorerPage';
import { HartsQualitySecurityPage } from './pages/harts/HartsQualitySecurityPage';
import { HartsWorkbenchPage } from './pages/harts/HartsWorkbenchPage';
import { HartsLakehousePage } from './pages/harts/HartsLakehousePage';
import { HartsGovernancePage } from './pages/harts/HartsGovernancePage';
import { HartsAIWorkspacePage } from './pages/harts/HartsAIWorkspacePage';
import { HartsPlatformPage } from './pages/harts/HartsPlatformPage';

const queryClient = new QueryClient();

function ProtectedRoute({ children }: { children: React.ReactNode }) {
  const { user, loading } = useAuth();
  if (loading) return <div style={{ padding: 40, textAlign: 'center' }}>Loading workspace...</div>;
  if (!user) return <Navigate to="/login" replace />;
  return <SaaSLayout>{children}</SaaSLayout>;
}

export default function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <ToastProvider>
        <AuthProvider>
          <BrowserRouter>
            <Routes>
              {/* Public Marketing & Legal Pages */}
              <Route path="/" element={<LandingPage />} />
              <Route path="/features" element={<FeaturesPublicPage />} />
              <Route path="/how-it-works" element={<HowItWorksPublicPage />} />
              <Route path="/pricing" element={<PricingPublicPage />} />
              <Route path="/about" element={<AboutPublicPage />} />
              <Route path="/contact" element={<ContactPublicPage />} />
              <Route path="/terms" element={<LegalPublicPage mode="terms" />} />
              <Route path="/privacy" element={<LegalPublicPage mode="privacy" />} />

              {/* Auth Pages */}
              <Route path="/login" element={<LoginPage />} />
              <Route path="/register" element={<RegisterPage />} />
              <Route path="/forgot-password" element={<ForgotPasswordPage />} />
              <Route path="/reset-password" element={<ResetPasswordPage />} />
              <Route path="/verify-email" element={<VerifyEmailPage />} />

              {/* Protected B2B SaaS Workspace */}
              <Route path="/app/dashboard" element={<ProtectedRoute><DashboardPage /></ProtectedRoute>} />
              <Route path="/app/assistant" element={<ProtectedRoute><AssistantPage /></ProtectedRoute>} />
              <Route path="/app/campaigns" element={<ProtectedRoute><CampaignsPage /></ProtectedRoute>} />
              <Route path="/app/campaigns/:id" element={<ProtectedRoute><CampaignDetailPage /></ProtectedRoute>} />
              <Route path="/app/agent" element={<ProtectedRoute><AgentTasksPage /></ProtectedRoute>} />
              <Route path="/app/creatives" element={<ProtectedRoute><CreativesPage /></ProtectedRoute>} />
              <Route path="/app/evidence" element={<ProtectedRoute><EvidencePage /></ProtectedRoute>} />
              <Route path="/app/experiments" element={<ProtectedRoute><ExperimentsPage /></ProtectedRoute>} />
              <Route path="/app/analytics" element={<ProtectedRoute><AnalyticsReportsPage /></ProtectedRoute>} />
              <Route path="/app/team" element={<ProtectedRoute><TeamPage /></ProtectedRoute>} />
              <Route path="/app/billing" element={<ProtectedRoute><BillingPage /></ProtectedRoute>} />
              <Route path="/app/settings" element={<ProtectedRoute><SettingsPage /></ProtectedRoute>} />

              {/* Harts Dataset: Lakehouse, Warehouse & 21-Agent Data Engineering */}
              <Route path="/app/harts/overview" element={<ProtectedRoute><HartsOverviewPage /></ProtectedRoute>} />
              <Route path="/app/harts/platform" element={<ProtectedRoute><HartsPlatformPage /></ProtectedRoute>} />
              <Route path="/app/harts/ai-workspace" element={<ProtectedRoute><HartsAIWorkspacePage /></ProtectedRoute>} />
              <Route path="/app/harts/sources" element={<ProtectedRoute><HartsSourcesPage /></ProtectedRoute>} />
              <Route path="/app/harts/explorer" element={<ProtectedRoute><HartsExplorerPage /></ProtectedRoute>} />
              <Route path="/app/harts/quality-security" element={<ProtectedRoute><HartsQualitySecurityPage /></ProtectedRoute>} />
              <Route path="/app/harts/workbench" element={<ProtectedRoute><HartsWorkbenchPage /></ProtectedRoute>} />
              <Route path="/app/harts/lakehouse" element={<ProtectedRoute><HartsLakehousePage /></ProtectedRoute>} />
              <Route path="/app/harts/governance" element={<ProtectedRoute><HartsGovernancePage /></ProtectedRoute>} />

              <Route path="*" element={<Navigate to="/" replace />} />
            </Routes>
          </BrowserRouter>
        </AuthProvider>
      </ToastProvider>
    </QueryClientProvider>
  );
}

