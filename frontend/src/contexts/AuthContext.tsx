import React, { createContext, useContext, useEffect, useState } from 'react';
import { getStoredTokens, saasApi, setStoredTokens } from '../services/saasApi';
import type { OrganizationSummary, UserInfo } from '../types/saas';

interface AuthContextValue {
  user: UserInfo | null;
  organization: OrganizationSummary | null;
  organizations: OrganizationSummary[];
  loading: boolean;
  login: (email: string, password: string) => Promise<void>;
  register: (payload: any) => Promise<any>;
  logout: () => Promise<void>;
  switchOrganization: (orgId: string) => Promise<void>;
  refreshMe: () => Promise<void>;
  hasPermission: (perm: string) => boolean;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<UserInfo | null>(null);
  const [organization, setOrganization] = useState<OrganizationSummary | null>(null);
  const [organizations, setOrganizations] = useState<OrganizationSummary[]>([]);
  const [loading, setLoading] = useState(true);

  async function refreshMe() {
    const { accessToken } = getStoredTokens();
    if (!accessToken) {
      setUser(null);
      setOrganization(null);
      setOrganizations([]);
      setLoading(false);
      return;
    }
    try {
      const data = await saasApi.me();
      setUser(data.user);
      setOrganization(data.organization);
      setOrganizations(data.organizations || []);
      setStoredTokens(accessToken, undefined, data.organization?.id || null);
    } catch {
      setStoredTokens(null, null, null);
      setUser(null);
      setOrganization(null);
      setOrganizations([]);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    refreshMe();
  }, []);

  async function login(email: string, password: string) {
    const res = await saasApi.login({ email, password });
    setStoredTokens(res.access_token, res.refresh_token, res.organization?.id || null);
    await refreshMe();
  }

  async function register(payload: any) {
    const res = await saasApi.register(payload);
    setStoredTokens(res.access_token, res.refresh_token, res.organization?.id || null);
    await refreshMe();
    return res;
  }

  async function logout() {
    try {
      await saasApi.logout();
    } catch {
      // ignore
    }
    setStoredTokens(null, null, null);
    setUser(null);
    setOrganization(null);
    setOrganizations([]);
  }

  async function switchOrganization(orgId: string) {
    setStoredTokens(getStoredTokens().accessToken, undefined, orgId);
    await refreshMe();
  }

  function hasPermission(perm: string) {
    return (organization?.permissions || []).includes(perm);
  }

  return (
    <AuthContext.Provider
      value={{ user, organization, organizations, loading, login, register, logout, switchOrganization, refreshMe, hasPermission }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth must be used within AuthProvider');
  return ctx;
}

