import React, { useEffect, useState } from 'react';
import { Check, Paperclip, Plus, Send, Sparkles, X } from 'lucide-react';
import { saasApi } from '../../services/saasApi';
import { StatusBadge } from '../../components/StatusBadge';
import { useToast } from '../../components/ui/ToastProvider';
import { useAuth } from '../../contexts/AuthContext';
import type { AgentTaskItem, ApprovalItem, CampaignItem } from '../../types/saas';

export function AssistantPage() {
  const { notify } = useToast();
  const { hasPermission } = useAuth();
  const [tab, setTab] = useState<'chat' | 'structured'>('chat');
  const [campaigns, setCampaigns] = useState<CampaignItem[]>([]);
  const [conversations, setConversations] = useState<any[]>([]);
  const [searchConv, setSearchConv] = useState('');
  const [activeConvId, setActiveConvId] = useState<string | null>(null);
  const [selectedCampaignId, setSelectedCampaignId] = useState<string>('');
  const [messages, setMessages] = useState<any[]>([]);
  const [inputMsg, setInputMsg] = useState('');
  const [sending, setSending] = useState(false);
  const [activeTask, setActiveTask] = useState<AgentTaskItem | null>(null);
  const [approvals, setApprovals] = useState<ApprovalItem[]>([]);
  const [attachments, setAttachments] = useState<any[]>([]);

  const [formType, setFormType] = useState<'budget_optimization' | 'campaign_analysis' | 'creative_analysis' | 'campaign_strategy'>('budget_optimization');
  const [structForm, setStructForm] = useState({
    objective: 'cost_per_outcome',
    budget_usd: 500,
    as_of: '2026-12-31',
    question: '',
    target_audience: '',
  });

  async function loadSidebar() {
    try {
      const [cRes, convRes, appRes] = await Promise.all([
        saasApi.campaigns({ limit: 100 }),
        saasApi.conversations(searchConv),
        saasApi.approvals('pending'),
      ]);
      setCampaigns(cRes.campaigns || []);
      setConversations(convRes.conversations || []);
      setApprovals(appRes.approvals || []);
    } catch (err: any) {
      notify(err.message, 'error');
    }
  }

  useEffect(() => {
    loadSidebar();
  }, [searchConv]);

  async function openConversation(convId: string) {
    setActiveConvId(convId);
    try {
      const res = await saasApi.conversationDetail(convId);
      setMessages(res.messages || []);
      if (res.conversation?.campaign_id) setSelectedCampaignId(res.conversation.campaign_id);
      const lastTaskId = [...(res.messages || [])].reverse().find((m: any) => m.task_id)?.task_id;
      if (lastTaskId) {
        const tasksRes = await saasApi.tasks();
        const found = (tasksRes.tasks || []).find((t: AgentTaskItem) => t.id === lastTaskId);
        if (found) setActiveTask(found);
      }
    } catch (err: any) {
      notify(err.message, 'error');
    }
  }

  function startNewConversation() {
    setActiveConvId(null);
    setMessages([]);
    setActiveTask(null);
    setAttachments([]);
  }

  async function handleFileAttach(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    const fd = new FormData();
    fd.append('file', file);
    if (selectedCampaignId) fd.append('campaign_id', selectedCampaignId);

    try {
      const isTabular = /\.(csv|xlsx|xls)$/i.test(file.name);
      const uploaded = isTabular ? await saasApi.uploadCsvEvidence(fd) : await saasApi.uploadCreative(fd);
      setAttachments((prev) => [...prev, { name: file.name, type: isTabular ? 'evidence_csv' : 'creative_media', ref: uploaded.id }]);
      notify(`Attached ${file.name} to your workspace.`, 'success');
    } catch (err: any) {
      notify(err.message, 'error');
    }
  }

  async function sendChat(overrideText?: string, overrideCampaignId?: string) {
    const text = (overrideText ?? inputMsg).trim();
    if (!text) return;
    setSending(true);
    try {
      const res = await saasApi.assistantChat({
        conversation_id: activeConvId,
        campaign_id: overrideCampaignId ?? (selectedCampaignId || null),
        message: text,
        attachments,
      });
      setActiveConvId(res.conversation_id);
      if (!overrideText) setInputMsg('');
      setAttachments([]);
      await openConversation(res.conversation_id);
      if (res.task) setActiveTask(res.task);
      await loadSidebar();
    } catch (err: any) {
      notify(err.message, 'error');
    } finally {
      setSending(false);
    }
  }

  async function submitStructured(e: React.FormEvent) {
    e.preventDefault();
    setSending(true);
    try {
      const task = await saasApi.runStructuredTask({
        task_type: formType,
        campaign_id: selectedCampaignId || null,
        objective: structForm.objective,
        budget_usd: Number(structForm.budget_usd),
        as_of: structForm.as_of,
        question: structForm.question || `Run ${formType.replace('_', ' ')}`,
        parameters: { target_audience: structForm.target_audience },
      });
      setActiveTask(task);
      await loadSidebar();
      notify(`Task completed (${task.status}).`, 'success');
    } catch (err: any) {
      notify(err.message, 'error');
    } finally {
      setSending(false);
    }
  }

  async function handleApproval(approvalId: string, decision: 'approved' | 'rejected') {
    try {
      await saasApi.decideApproval(approvalId, { decision, review_note: `Reviewed in H&R AI Assistant` });
      notify(`Proposal ${decision}.`, 'success');
      await loadSidebar();
      if (activeConvId) await openConversation(activeConvId);
    } catch (err: any) {
      notify(err.message, 'error');
    }
  }

  const taskApprovals = activeTask ? approvals.filter((a) => a.task_id === activeTask.id) : [];

  return (
    <>
      <div className="page-header">
        <div>
          <h1 className="page-title">H&amp;R AI Assistant</h1>
          <p className="page-subtitle">
            Describe your marketing objective in natural language or via structured forms. Ambiguous requests trigger clarification questions before execution.
          </p>
        </div>
        <div className="tabs">
          <button className={`tab-btn ${tab === 'chat' ? 'active' : ''}`} onClick={() => setTab('chat')}>Conversational Workspace</button>
          <button className={`tab-btn ${tab === 'structured' ? 'active' : ''}`} onClick={() => setTab('structured')}>Structured Forms</button>
        </div>
      </div>

      <div className="grid" style={{ gridTemplateColumns: '260px 1fr 380px', alignItems: 'start' }}>
        {/* LEFT: CONVERSATION HISTORY */}
        <div className="card" style={{ padding: 14 }}>
          <button className="btn btn-primary" style={{ width: '100%', marginBottom: 10 }} onClick={startNewConversation}>
            <Plus size={15} /> New Conversation
          </button>
          <input
            className="input"
            placeholder="Search conversations..."
            value={searchConv}
            onChange={(e) => setSearchConv(e.target.value)}
            style={{ marginBottom: 10, fontSize: 12 }}
          />
          <div style={{ display: 'flex', flexDirection: 'column', gap: 6, maxHeight: 460, overflowY: 'auto' }}>
            {conversations.map((c) => (
              <button
                key={c.id}
                onClick={() => openConversation(c.id)}
                className="quick-action-tile"
                style={{
                  textAlign: 'left',
                  padding: '9px 10px',
                  background: c.id === activeConvId ? '#ede9fe' : '#f8faff',
                  borderColor: c.id === activeConvId ? '#8b5cf6' : undefined,
                  cursor: 'pointer',
                }}
              >
                <div style={{ fontSize: 12, fontWeight: 600, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', width: '100%' }}>
                  {c.title}
                </div>
              </button>
            ))}
          </div>
        </div>

        {/* CENTER: CHAT OR STRUCTURED FORMS */}
        <div className="card" style={{ minHeight: 540, display: 'flex', flexDirection: 'column' }}>
          <div className="field" style={{ marginBottom: 12 }}>
            <label>Campaign Context (optional — leave blank to test clarification)</label>
            <select className="select" value={selectedCampaignId} onChange={(e) => setSelectedCampaignId(e.target.value)}>
              <option value="">-- No campaign selected --</option>
              {campaigns.map((c) => (
                <option key={c.id} value={c.id}>{c.name} (${c.budget_usd})</option>
              ))}
            </select>
          </div>

          {tab === 'chat' ? (
            <>
              <div style={{ flex: 1, overflowY: 'auto', display: 'flex', flexDirection: 'column', gap: 10, maxHeight: 380, padding: '6px 2px' }}>
                {messages.length === 0 ? (
                  <div className="alert alert-info">
                    <strong>Try asking:</strong>
                    <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, marginTop: 8 }}>
                      {[
                        'Optimize my advertising budget.',
                        'Analyze my campaign performance and evidence.',
                        'Recommend A/B experiments.',
                      ].map((prompt) => (
                        <button key={prompt} className="btn" style={{ fontSize: 12, padding: '5px 10px' }} onClick={() => sendChat(prompt)}>
                          {prompt}
                        </button>
                      ))}
                    </div>
                  </div>
                ) : (
                  messages.map((m) => (
                    <div
                      key={m.id}
                      style={{
                        alignSelf: m.role === 'user' ? 'flex-end' : 'flex-start',
                        maxWidth: '88%',
                        background: m.role === 'user' ? '#6d4aff' : '#f1f5f9',
                        color: m.role === 'user' ? '#ffffff' : '#16162d',
                        padding: '10px 14px',
                        borderRadius: 14,
                        fontSize: 13,
                        whiteSpace: 'pre-wrap',
                      }}
                    >
                      <div>{m.content}</div>
                      {(m.clarification_questions || []).length > 0 && (
                        <div style={{ marginTop: 8, display: 'flex', flexWrap: 'wrap', gap: 6 }}>
                          {m.clarification_questions.flatMap((q: any) =>
                            (q.options || []).map((opt: any) => (
                              <button
                                key={opt.id}
                                className="btn"
                                style={{ fontSize: 11, padding: '4px 10px' }}
                                onClick={() => {
                                  setSelectedCampaignId(opt.id);
                                  sendChat(`Use campaign ${opt.label}`, opt.id);
                                }}
                              >
                                Select: {opt.label}
                              </button>
                            ))
                          )}
                        </div>
                      )}
                    </div>
                  ))
                )}
              </div>

              {attachments.length > 0 && (
                <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginBottom: 8 }}>
                  {attachments.map((a, idx) => <span key={idx} className="badge badge-info">{a.name}</span>)}
                </div>
              )}

              <div style={{ display: 'flex', gap: 8, marginTop: 12, alignItems: 'center' }}>
                <label className="btn" style={{ padding: '8px 12px' }} title="Attach CSV, Excel, Image, or Video">
                  <Paperclip size={15} />
                  <input type="file" hidden onChange={handleFileAttach} />
                </label>
                <input
                  className="input"
                  placeholder="Describe your marketing objective or ask a question..."
                  value={inputMsg}
                  onChange={(e) => setInputMsg(e.target.value)}
                  onKeyDown={(e) => e.key === 'Enter' && !e.shiftKey && sendChat()}
                />
                <button className="btn btn-primary" disabled={sending} onClick={() => sendChat()}>
                  <Send size={15} />
                </button>
              </div>
            </>
          ) : (
            <form onSubmit={submitStructured} style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
              <div className="field">
                <label>Business Workflow</label>
                <select className="select" value={formType} onChange={(e) => setFormType(e.target.value as any)}>
                  <option value="budget_optimization">Budget Optimization</option>
                  <option value="campaign_analysis">Campaign Analysis</option>
                  <option value="creative_analysis">Creative Analysis</option>
                  <option value="campaign_strategy">New Campaign Strategy</option>
                </select>
              </div>
              <div className="form-grid">
                <div className="field">
                  <label>Objective</label>
                  <select className="select" value={structForm.objective} onChange={(e) => setStructForm({ ...structForm, objective: e.target.value })}>
                    <option value="cost_per_outcome">cost_per_outcome</option>
                    <option value="max_confirmed_outcomes">max_confirmed_outcomes</option>
                    <option value="net_value">net_value</option>
                  </select>
                </div>
                <div className="field">
                  <label>Budget (USD)</label>
                  <input className="input" type="number" min="0" value={structForm.budget_usd} onChange={(e) => setStructForm({ ...structForm, budget_usd: Number(e.target.value) })} />
                </div>
                <div className="field">
                  <label>Evidence Cutoff (as_of)</label>
                  <input className="input" type="date" value={structForm.as_of} onChange={(e) => setStructForm({ ...structForm, as_of: e.target.value })} />
                </div>
              </div>
              <div className="field">
                <label>Specific Question / Constraints</label>
                <textarea className="textarea" value={structForm.question} onChange={(e) => setStructForm({ ...structForm, question: e.target.value })} placeholder="Which placements should receive the budget?" />
              </div>
              <button className="btn btn-primary" type="submit" disabled={sending}>
                <Sparkles size={15} /> {sending ? 'Executing...' : 'Execute Structured Task'}
              </button>
            </form>
          )}
        </div>

        {/* RIGHT: LIVE EXECUTION, EVIDENCE & APPROVALS */}
        <div className="card" style={{ maxHeight: 620, overflowY: 'auto' }}>
          <h3 className="card-title">Task Execution &amp; Approvals</h3>
          {!activeTask ? (
            <div style={{ fontSize: 13, color: '#646a86' }}>
              Submit a request or select a conversation to inspect dynamic tool calls, retrieved evidence, and approval gates.
            </div>
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                <StatusBadge status={activeTask.status} />
                <span className="mono">{activeTask.operating_mode}</span>
              </div>
              <div style={{ fontSize: 13 }}><strong>Objective:</strong> {activeTask.interpreted_objective}</div>
              <div>
                <div style={{ fontSize: 12, fontWeight: 700, color: '#646a86', marginBottom: 4 }}>Tools Selected ({activeTask.tools_selected.length})</div>
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: 4 }}>
                  {activeTask.tools_selected.map((t, i) => <span key={i} className="badge badge-muted mono">{t}</span>)}
                </div>
              </div>

              {(activeTask.result?.allocations || []).length > 0 && (
                <div>
                  <div style={{ fontSize: 12, fontWeight: 700, color: '#646a86', marginBottom: 4 }}>Proposed Allocations</div>
                  {activeTask.result.allocations.map((a: any, i: number) => (
                    <div key={i} className="alert" style={{ padding: '6px 10px', marginBottom: 4 }}>
                      <strong>{a.ad_variant_id}</strong> ({a.scope?.scope_id}): <strong>${a.allocation_usd}</strong>
                    </div>
                  ))}
                </div>
              )}

              {taskApprovals.map((app) => (
                <div key={app.id} className="alert alert-warning">
                  <div style={{ fontWeight: 700 }}>{app.title}</div>
                  <div style={{ fontSize: 12, margin: '4px 0 8px' }}>Budget impact: <strong>${app.budget_impact_usd}</strong></div>
                  {hasPermission('agent:approve') ? (
                    <div style={{ display: 'flex', gap: 8 }}>
                      <button className="btn btn-primary" style={{ padding: '5px 12px', fontSize: 12 }} onClick={() => handleApproval(app.id, 'approved')}>
                        <Check size={13} /> Approve
                      </button>
                      <button className="btn" style={{ padding: '5px 12px', fontSize: 12 }} onClick={() => handleApproval(app.id, 'rejected')}>
                        <X size={13} /> Reject
                      </button>
                    </div>
                  ) : (
                    <div style={{ fontSize: 11 }}>Manager/Owner role required to approve.</div>
                  )}
                </div>
              ))}

              <div>
                <div style={{ fontSize: 12, fontWeight: 700, color: '#646a86', marginBottom: 4 }}>Execution Logs ({activeTask.execution_logs.length})</div>
                <div style={{ display: 'flex', flexDirection: 'column', gap: 4, fontSize: 11 }}>
                  {activeTask.execution_logs.map((l: any, idx: number) => (
                    <div key={idx} className="mono" style={{ background: '#f8faff', padding: 6, borderRadius: 6 }}>
                      [{l.tool || l.stage}] {l.summary || l.message}
                    </div>
                  ))}
                </div>
              </div>
            </div>
          )}
        </div>
      </div>
    </>
  );
}

