import React, { useCallback, useEffect, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  Database,
  Download,
  FileSpreadsheet,
  FileText,
  GitCompare,
  Image as ImageIcon,
  LayoutDashboard,
  RefreshCw,
  Search,
  Settings as SettingsIcon,
  Sparkles,
  Upload,
  X,
  XCircle,
} from 'lucide-react';
import { apiFetch, apiUrl, downloadExport, formatBytes, formatMoney, getApiKey, setApiKey } from './api';
import Inspector from './components/Inspector';
import CrossVerify from './components/CrossVerify';
import './style.css';

const ACCEPT = '.pdf,.jpg,.jpeg,.png,.tif,.tiff,.xlsx,.xls,.csv';

function fileIcon(fileType) {
  if (fileType === 'image') return <ImageIcon size={16} />;
  if (fileType === 'excel' || fileType === 'csv') return <FileSpreadsheet size={16} />;
  return <FileText size={16} />;
}

function App() {
  const [nav, setNav] = useState('dashboard');
  const [docs, setDocs] = useState([]);
  const [stats, setStats] = useState(null);
  const [health, setHealth] = useState(null);
  const [crossVerify, setCrossVerify] = useState(null);
  const [cvLoading, setCvLoading] = useState(false);

  const [selected, setSelected] = useState(null);
  const [inspectorLoading, setInspectorLoading] = useState(false);

  const [searchMode, setSearchMode] = useState('keyword');
  const [query, setQuery] = useState('');
  const [statusFilter, setStatusFilter] = useState('');
  const [typeFilter, setTypeFilter] = useState('');
  const [semanticResults, setSemanticResults] = useState(null);
  const [semanticEngine, setSemanticEngine] = useState('');

  const [uploadQueue, setUploadQueue] = useState([]);
  const [dragging, setDragging] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [toast, setToast] = useState(null);
  const [apiKeyInput, setApiKeyInput] = useState(getApiKey());

  const fileInputRef = useRef(null);

  const notify = useCallback((text, tone = 'info') => {
    setToast({ text, tone });
    setTimeout(() => {
      setToast((curr) => (curr?.text === text ? null : curr));
    }, 4500);
  }, []);

  const loadDocs = useCallback(async () => {
    try {
      const params = new URLSearchParams();
      if (searchMode === 'keyword' && query.trim()) params.set('q', query.trim());
      if (statusFilter) params.set('status', statusFilter);
      if (typeFilter) params.set('file_type', typeFilter);
      params.set('limit', '100');
      const data = await apiFetch(`/documents?${params.toString()}`);
      setDocs(data);
    } catch (e) {
      notify(e.message, 'error');
    }
  }, [searchMode, query, statusFilter, typeFilter, notify]);

  const loadStats = useCallback(async () => {
    try {
      setStats(await apiFetch('/stats'));
    } catch {
      // Quietly ignore when backend is briefly restarting
    }
  }, []);

  const loadHealth = useCallback(async () => {
    try {
      setHealth(await apiFetch('/health'));
    } catch {
      setHealth(null);
    }
  }, []);

  const loadCrossVerify = useCallback(async () => {
    setCvLoading(true);
    try {
      setCrossVerify(await apiFetch('/cross-verify'));
    } catch (e) {
      notify(e.message, 'error');
    } finally {
      setCvLoading(false);
    }
  }, [notify]);

  const runSemantic = useCallback(async (q) => {
    if (!q.trim()) {
      setSemanticResults(null);
      return;
    }
    try {
      const res = await apiFetch(`/search/semantic?q=${encodeURIComponent(q.trim())}&limit=20`);
      setSemanticResults(res.results || []);
      setSemanticEngine(res.engine || '');
    } catch (e) {
      notify(e.message, 'error');
    }
  }, [notify]);

  const refreshAll = useCallback(() => {
    loadDocs();
    loadStats();
    loadHealth();
    if (nav === 'cross-verify') loadCrossVerify();
    if (searchMode === 'semantic' && query.trim()) runSemantic(query);
  }, [loadDocs, loadStats, loadHealth, loadCrossVerify, runSemantic, nav, searchMode, query]);

  useEffect(() => {
    loadDocs();
    loadStats();
    loadHealth();
  }, [loadDocs, loadStats, loadHealth]);

  useEffect(() => {
    const id = setInterval(() => {
      loadDocs();
      loadStats();
    }, 3000);
    return () => clearInterval(id);
  }, [loadDocs, loadStats]);

  useEffect(() => {
    if (nav === 'cross-verify') loadCrossVerify();
  }, [nav, loadCrossVerify]);

  useEffect(() => {
    if (searchMode !== 'semantic') {
      setSemanticResults(null);
      return;
    }
    const timer = setTimeout(() => runSemantic(query), 280);
    return () => clearTimeout(timer);
  }, [searchMode, query, runSemantic]);

  const openDocument = async (docId) => {
    setInspectorLoading(true);
    if (nav === 'cross-verify' || nav === 'settings' || nav === 'upload') {
      setNav('documents');
    }
    try {
      const detail = await apiFetch(`/documents/${docId}`);
      setSelected(detail);
    } catch (e) {
      notify(e.message, 'error');
    } finally {
      setInspectorLoading(false);
    }
  };

  const addFiles = (fileList) => {
    const incoming = Array.from(fileList || []);
    setUploadQueue((prev) => [...prev, ...incoming].slice(0, 20));
  };

  const handleUpload = async () => {
    if (!uploadQueue.length || uploading) return;
    setUploading(true);
    try {
      const form = new FormData();
      uploadQueue.forEach((f) => form.append('files', f));
      const res = await apiFetch('/documents', { method: 'POST', body: form });
      notify(res.message || `Uploaded ${uploadQueue.length} file(s)`, 'success');
      setUploadQueue([]);
      if (fileInputRef.current) fileInputRef.current.value = '';
      await Promise.all([loadDocs(), loadStats()]);
    } catch (e) {
      notify(e.message, 'error');
    } finally {
      setUploading(false);
    }
  };

  const handleSave = async (docId, data) => {
    try {
      const updated = await apiFetch(`/documents/${docId}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ data }),
      });
      const detail = await apiFetch(`/documents/${docId}`);
      setSelected(detail || updated);
      notify('Corrections saved & validation re-run.', 'success');
      refreshAll();
    } catch (e) {
      notify(e.message, 'error');
    }
  };

  const handleRetry = async (docId, force = false) => {
    try {
      await apiFetch(`/documents/${docId}/retry${force ? '?force=true' : ''}`, { method: 'POST' });
      notify(force ? 'Document queued for reprocessing.' : 'Failed document requeued.', 'success');
      refreshAll();
      setTimeout(() => openDocument(docId), 800);
    } catch (e) {
      notify(e.message, 'error');
    }
  };

  const handleRetryAllFailed = async () => {
    try {
      const res = await apiFetch('/documents/retry-failed', { method: 'POST' });
      notify(`Requeued ${res.requeued} failed job(s).`, 'success');
      refreshAll();
    } catch (e) {
      notify(e.message, 'error');
    }
  };

  const handleDelete = async (docId, filename) => {
    if (!window.confirm(`Delete "${filename}" and its extracted data?`)) return;
    try {
      await apiFetch(`/documents/${docId}`, { method: 'DELETE' });
      if (selected?.id === docId) setSelected(null);
      notify(`Deleted "${filename}".`, 'info');
      refreshAll();
    } catch (e) {
      notify(e.message, 'error');
    }
  };

  const handleExport = async (type) => {
    try {
      await downloadExport(`/export/${type}`, `careguide_invoices_export.${type}`);
      notify(`Exported ${type.toUpperCase()} report.`, 'success');
    } catch (e) {
      notify(e.message, 'error');
    }
  };

  const byStatus = stats?.by_status || {};
  const byType = stats?.by_type || {};
  const totalDocs = stats?.total_documents ?? docs.length;
  const failedCount = byStatus.failed ?? docs.filter((d) => d.status === 'failed').length;
  const activeJobs = (byStatus.queued ?? 0) + (byStatus.processing ?? 0);

  const navItems = [
    { id: 'dashboard', label: 'Overview', icon: LayoutDashboard },
    { id: 'documents', label: 'Documents', icon: FileText, badge: totalDocs },
    { id: 'upload', label: 'Upload', icon: Upload },
    { id: 'cross-verify', label: 'Cross-Verify', icon: GitCompare, badge: stats?.cross_verify?.discrepancies || null },
    { id: 'settings', label: 'System', icon: SettingsIcon },
  ];

  const displayedList =
    searchMode === 'semantic' && query.trim() && semanticResults ? semanticResults : docs;

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-mark">CG</div>
          <div>
            <strong>Care Guide</strong>
            <span>Document Intelligence</span>
          </div>
        </div>

        <div className="nav-label">WORKSPACE</div>
        <nav className="nav-list">
          {navItems.map((item) => {
            const Icon = item.icon;
            return (
              <button
                key={item.id}
                className={`nav-btn ${nav === item.id ? 'active' : ''}`}
                onClick={() => setNav(item.id)}
              >
                <Icon size={18} />
                <span>{item.label}</span>
                {item.badge ? <span className="nav-badge">{item.badge}</span> : null}
              </button>
            );
          })}
        </nav>

        <div className="sidebar-status">
          <div className="status-card">
            <div className="status-dot-row">
              <span className={`dot ${health ? 'online' : 'offline'}`} />
              <strong>{health ? 'API Connected' : 'API Offline'}</strong>
            </div>
            <p>
              OCR: {health?.tesseract?.available ? `Tesseract ${health.tesseract.version || ''}` : 'Not found'}
              <br />
              Search: FAISS ({health?.semantic_search?.indexed_documents ?? 0} docs)
            </p>
          </div>
          <div className="sidebar-foot">Local Open-Source Stack · v2.0</div>
        </div>
      </aside>

      <div className="main-area">
        <header className="topbar">
          <div>
            <span className="breadcrumb">
              Care Guide <span>/</span> {navItems.find((n) => n.id === nav)?.label}
            </span>
          </div>
          <div className="topbar-actions">
            {activeJobs > 0 && (
              <span className="active-chip">
                <RefreshCw size={13} className="spin" /> {activeJobs} processing
              </span>
            )}
            <button className="btn-outline-sm" onClick={() => handleExport('csv')}>
              <Download size={14} /> Export CSV
            </button>
            <button className="btn-outline-sm" onClick={refreshAll}>
              <RefreshCw size={14} /> Refresh
            </button>
          </div>
        </header>

        <main className="page-body">
          {nav === 'dashboard' && (
            <>
              <div className="page-header">
                <div>
                  <span className="eyebrow">AI DOCUMENT INTELLIGENCE PLATFORM</span>
                  <h1>Operations Overview</h1>
                  <p>Multi-format ingestion, OCR extraction, Decimal validation, and PDF↔Excel reconciliation.</p>
                </div>
                <div className="header-btns">
                  {failedCount > 0 && (
                    <button className="btn-outline" onClick={handleRetryAllFailed}>
                      <RefreshCw size={15} /> Retry Failed ({failedCount})
                    </button>
                  )}
                  <button className="btn-primary" onClick={() => setNav('upload')}>
                    <Upload size={15} /> Upload Documents
                  </button>
                </div>
              </div>

              <section className="stats-grid">
                <div className="stat-card">
                  <div className="stat-top">
                    <span className="stat-label">Total Documents</span>
                    <span className="stat-ico tone-sky"><FileText size={18} /></span>
                  </div>
                  <strong className="stat-value">{totalDocs}</strong>
                  <span className="stat-sub">Avg {stats?.avg_duration_ms ? `${stats.avg_duration_ms.toFixed(0)} ms/doc` : '—'}</span>
                </div>
                <div className="stat-card">
                  <div className="stat-top">
                    <span className="stat-label">Completed</span>
                    <span className="stat-ico tone-emerald"><CheckCircle2 size={18} /></span>
                  </div>
                  <strong className="stat-value">{byStatus.completed ?? 0}</strong>
                  <span className="stat-sub">Success rate {stats?.success_rate ?? 0}%</span>
                </div>
                <div className="stat-card">
                  <div className="stat-top">
                    <span className="stat-label">Needs Review</span>
                    <span className="stat-ico tone-amber"><AlertTriangle size={18} /></span>
                  </div>
                  <strong className="stat-value">{byStatus.review ?? 0}</strong>
                  <span className="stat-sub">{stats?.total_issues ?? 0} total validation issue(s)</span>
                </div>
                <div className="stat-card">
                  <div className="stat-top">
                    <span className="stat-label">Failed Jobs</span>
                    <span className="stat-ico tone-rose"><XCircle size={18} /></span>
                  </div>
                  <strong className="stat-value">{failedCount}</strong>
                  <span className="stat-sub">{stats?.cross_verify?.discrepancies ?? 0} cross-check discrepancy</span>
                </div>
              </section>

              <section className="overview-bars">
                <div className="panel compact-panel">
                  <h3>Document Formats</h3>
                  <div className="bar-list">
                    {['pdf', 'image', 'excel', 'csv'].map((t) => {
                      const count = byType[t] || 0;
                      const pct = totalDocs ? Math.round((count / totalDocs) * 100) : 0;
                      return (
                        <div className="bar-row" key={t}>
                          <span className="bar-name">{t.toUpperCase()}</span>
                          <div className="bar-track">
                            <div className={`bar-fill fill-${t}`} style={{ width: `${pct}%` }} />
                          </div>
                          <span className="bar-val">{count}</span>
                        </div>
                      );
                    })}
                  </div>
                </div>
                <div className="panel compact-panel">
                  <h3>Invoiced Value Summary</h3>
                  {Object.keys(stats?.currency_totals || {}).length === 0 ? (
                    <p className="muted-sm">Upload invoices to aggregate extracted totals by currency.</p>
                  ) : (
                    <div className="currency-grid">
                      {Object.entries(stats.currency_totals).map(([curr, amt]) => (
                        <div className="currency-card" key={curr}>
                          <span>{curr}</span>
                          <strong>{formatMoney(amt)}</strong>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </section>
            </>
          )}

          {(nav === 'dashboard' || nav === 'upload') && (
            <section className="panel upload-panel">
              <div className="panel-head">
                <div>
                  <h2>Upload Documents</h2>
                  <p>PDF, JPG, PNG, TIFF (multi-frame), XLSX, XLS, and CSV · Max 25 MB per file · Up to 20 files/batch.</p>
                </div>
                <span className="meta-chip chip-teal">MAGIC-BYTE VERIFIED</span>
              </div>
              <div
                className={`dropzone ${dragging ? 'dragging' : ''}`}
                onDragOver={(e) => {
                  e.preventDefault();
                  setDragging(true);
                }}
                onDragLeave={(e) => {
                  e.preventDefault();
                  setDragging(false);
                }}
                onDrop={(e) => {
                  e.preventDefault();
                  setDragging(false);
                  addFiles(e.dataTransfer.files);
                }}
                onClick={() => fileInputRef.current?.click()}
              >
                <input
                  ref={fileInputRef}
                  type="file"
                  multiple
                  accept={ACCEPT}
                  hidden
                  onChange={(e) => addFiles(e.target.files)}
                />
                <div className="drop-icon"><Upload size={26} /></div>
                <h3>Drag &amp; drop invoices here, or click to browse</h3>
                <p>Digital PDFs, scanned receipts, multi-sheet Excel workbooks, and CSV ledgers supported</p>
              </div>

              {uploadQueue.length > 0 && (
                <div className="queue-box">
                  <div className="queue-head">
                    <strong>{uploadQueue.length} file(s) ready</strong>
                    <button className="btn-ghost-sm" onClick={() => setUploadQueue([])}>Clear</button>
                  </div>
                  <div className="chip-list">
                    {uploadQueue.map((f, idx) => (
                      <span className="file-chip" key={`${f.name}-${idx}`}>
                        {f.name} <small>({formatBytes(f.size)})</small>
                        <button
                          onClick={(e) => {
                            e.stopPropagation();
                            setUploadQueue((prev) => prev.filter((_, j) => j !== idx));
                          }}
                        >
                          <X size={13} />
                        </button>
                      </span>
                    ))}
                  </div>
                  <button className="btn-primary" disabled={uploading} onClick={handleUpload}>
                    <Upload size={15} /> {uploading ? 'Uploading...' : `Process ${uploadQueue.length} File(s)`}
                  </button>
                </div>
              )}
            </section>
          )}

          {(nav === 'dashboard' || nav === 'documents') && (
            <section className="workspace-grid">
              <div className="panel list-panel">
                <div className="panel-head">
                  <div>
                    <h2>Document Library</h2>
                    <p>
                      {searchMode === 'semantic'
                        ? `Semantic search powered by ${semanticEngine || 'FAISS IndexFlatIP'}`
                        : 'Keyword search across filenames, extracted text, and invoice JSON'}
                    </p>
                  </div>
                  <span className="meta-chip">{displayedList.length} shown</span>
                </div>

                <div className="search-controls">
                  <div className="search-mode-toggle">
                    <button
                      className={searchMode === 'keyword' ? 'active' : ''}
                      onClick={() => setSearchMode('keyword')}
                    >
                      <Search size={13} /> Keyword
                    </button>
                    <button
                      className={searchMode === 'semantic' ? 'active' : ''}
                      onClick={() => setSearchMode('semantic')}
                    >
                      <Sparkles size={13} /> Semantic (FAISS)
                    </button>
                  </div>

                  <div className="search-input-wrap">
                    <Search size={16} />
                    <input
                      value={query}
                      onChange={(e) => setQuery(e.target.value)}
                      placeholder={
                        searchMode === 'semantic'
                          ? 'Describe invoice content (e.g. medical supplies BDT)...'
                          : 'Search invoice #, supplier, filename, or text...'
                      }
                    />
                    {query && (
                      <button className="clear-q" onClick={() => setQuery('')}>
                        <X size={14} />
                      </button>
                    )}
                  </div>
                </div>

                {searchMode === 'keyword' && (
                  <div className="filter-row">
                    <div className="filter-pills">
                      {['', 'completed', 'review', 'failed', 'processing'].map((st) => (
                        <button
                          key={st || 'all'}
                          className={`filter-pill ${statusFilter === st ? 'active' : ''}`}
                          onClick={() => setStatusFilter(st)}
                        >
                          {st || 'All'}
                        </button>
                      ))}
                    </div>
                    <select
                      className="type-select"
                      value={typeFilter}
                      onChange={(e) => setTypeFilter(e.target.value)}
                    >
                      <option value="">All formats</option>
                      <option value="pdf">PDF</option>
                      <option value="image">Image (OCR)</option>
                      <option value="excel">Excel</option>
                      <option value="csv">CSV</option>
                    </select>
                  </div>
                )}

                <div className="table-scroll">
                  <table className="doc-table">
                    <thead>
                      <tr>
                        <th>Document</th>
                        <th>Invoice / Total</th>
                        <th>Status</th>
                        {searchMode === 'semantic' && query.trim() && <th>Score</th>}
                      </tr>
                    </thead>
                    <tbody>
                      {displayedList.map((d) => {
                        const inv = d.invoice_number ?? d.data?.invoice_number;
                        const tot = d.total ?? d.data?.total;
                        const cur = d.currency ?? d.data?.currency;
                        const issueCount = d.issues?.length || 0;
                        const isActive = selected?.id === d.id;
                        return (
                          <tr
                            key={d.id}
                            className={`doc-row ${isActive ? 'active' : ''}`}
                            onClick={() => openDocument(d.id)}
                          >
                            <td>
                              <div className="file-cell">
                                <span className={`file-ico ico-${d.file_type || 'pdf'}`}>
                                  {fileIcon(d.file_type)}
                                </span>
                                <div className="file-meta">
                                  <strong title={d.filename}>{d.filename}</strong>
                                  <span>
                                    {(d.file_type || 'doc').toUpperCase()}
                                    {d.is_scanned ? ' · OCR' : ''}
                                    {issueCount > 0 ? ` · ${issueCount} issue${issueCount > 1 ? 's' : ''}` : ''}
                                  </span>
                                  {d.snippet && <em className="semantic-snippet">{d.snippet}</em>}
                                </div>
                              </div>
                            </td>
                            <td>
                              <div className="inv-cell">
                                <span>{inv || '—'}</span>
                                <strong>{formatMoney(tot, cur)}</strong>
                              </div>
                            </td>
                            <td>
                              <span className={`pill pill-${d.status}`}>{d.status}</span>
                              {(d.status === 'queued' || d.status === 'processing') && (
                                <div className="mini-progress">
                                  <div style={{ width: `${Math.max(8, d.progress || 10)}%` }} />
                                </div>
                              )}
                            </td>
                            {searchMode === 'semantic' && query.trim() && (
                              <td>
                                <span className="score-badge">
                                  {d.score !== undefined ? `${(d.score * 100).toFixed(0)}%` : '—'}
                                </span>
                              </td>
                            )}
                          </tr>
                        );
                      })}
                      {displayedList.length === 0 && (
                        <tr>
                          <td colSpan={searchMode === 'semantic' ? 4 : 3} className="empty-td">
                            {searchMode === 'semantic' && query.trim()
                              ? 'No semantically similar documents matched your query.'
                              : 'No documents found. Upload invoices above to get started.'}
                          </td>
                        </tr>
                      )}
                    </tbody>
                  </table>
                </div>
              </div>

              <Inspector
                doc={selected}
                loading={inspectorLoading}
                onSave={handleSave}
                onRetry={handleRetry}
                onDelete={handleDelete}
                onClose={selected ? () => setSelected(null) : null}
              />
            </section>
          )}

          {nav === 'cross-verify' && (
            <CrossVerify
              data={crossVerify}
              loading={cvLoading}
              onRefresh={loadCrossVerify}
              onInspect={openDocument}
            />
          )}

          {nav === 'settings' && (
            <div className="settings-grid">
              <div className="panel">
                <div className="panel-head">
                  <div>
                    <h2>System Diagnostics</h2>
                    <p>Live status reported by the FastAPI backend.</p>
                  </div>
                  <button className="btn-outline-sm" onClick={loadHealth}>
                    <RefreshCw size={14} /> Check
                  </button>
                </div>
                <div className="diag-list">
                  <div className="diag-row">
                    <span><Activity size={15} /> Backend API</span>
                    <span className={`pill pill-${health ? 'completed' : 'failed'}`}>
                      {health ? `Online v${health.version}` : 'Offline'}
                    </span>
                  </div>
                  <div className="diag-row">
                    <span><ImageIcon size={15} /> Tesseract OCR</span>
                    <span className={`pill pill-${health?.tesseract?.available ? 'completed' : 'review'}`}>
                      {health?.tesseract?.available ? `v${health.tesseract.version}` : 'Not Installed'}
                    </span>
                  </div>
                  <div className="diag-row">
                    <span><Sparkles size={15} /> Vector Search (FAISS)</span>
                    <span className={`pill pill-${health?.semantic_search?.faiss_available ? 'completed' : 'failed'}`}>
                      {health?.semantic_search?.provider || '—'} ({health?.semantic_search?.indexed_documents ?? 0} docs)
                    </span>
                  </div>
                  <div className="diag-row">
                    <span><Database size={15} /> Keyword Index (SQLite FTS5)</span>
                    <span className={`pill pill-${health?.fts5_available ? 'completed' : 'review'}`}>
                      {health?.fts5_available ? 'Active' : 'LIKE fallback'}
                    </span>
                  </div>
                  <div className="diag-row">
                    <span><FileText size={15} /> Extraction Engine</span>
                    <span className="meta-chip">{health?.extraction_engine || '—'}</span>
                  </div>
                </div>
              </div>

              <div className="panel">
                <div className="panel-head">
                  <div>
                    <h2>API Access &amp; Export</h2>
                    <p>Optional shared API key stored locally in your browser.</p>
                  </div>
                </div>
                <div className="field-group">
                  <label>X-API-Key Header (Optional)</label>
                  <input
                    type="password"
                    value={apiKeyInput}
                    placeholder="Leave blank if APP_API_KEY is not set"
                    onChange={(e) => {
                      setApiKeyInput(e.target.value);
                      setApiKey(e.target.value);
                    }}
                  />
                </div>
                <div className="export-row">
                  <button className="btn-outline" onClick={() => handleExport('csv')}>
                    <Download size={15} /> Export CSV
                  </button>
                  <button className="btn-outline" onClick={() => handleExport('json')}>
                    <Download size={15} /> Export JSON
                  </button>
                  <a className="btn-outline" href={apiUrl('/docs')} target="_blank" rel="noreferrer">
                    Open Swagger API Docs
                  </a>
                </div>
              </div>
            </div>
          )}

          <footer className="app-footer">
            <span>Care Guide · AI-Powered Document Intelligence Assessment Prototype</span>
            <span>Verify extracted financial figures before accounting use.</span>
          </footer>
        </main>
      </div>

      {toast && (
        <div className={`toast toast-${toast.tone}`} role="status" onClick={() => setToast(null)}>
          <span>{toast.text}</span>
          <X size={15} />
        </div>
      )}
    </div>
  );
}

createRoot(document.getElementById('root')).render(<App />);
