import React, { useEffect, useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  Code2,
  Download,
  FileText,
  History as HistoryIcon,
  Plus,
  RefreshCw,
  Save,
  ShieldAlert,
  Trash2,
  X,
} from 'lucide-react';
import { apiUrl, formatBytes, formatDateTime, formatMoney } from '../api';

const EMPTY_DATA = {
  invoice_number: '',
  invoice_date: '',
  supplier_name: '',
  customer_name: '',
  currency: '',
  subtotal: '',
  tax: '',
  total: '',
  line_items: [],
};

function toFormState(data) {
  const d = data || {};
  return {
    invoice_number: d.invoice_number ?? '',
    invoice_date: d.invoice_date ?? '',
    supplier_name: d.supplier_name ?? '',
    customer_name: d.customer_name ?? '',
    currency: d.currency ?? '',
    subtotal: d.subtotal ?? '',
    tax: d.tax ?? '',
    total: d.total ?? '',
    line_items: Array.isArray(d.line_items)
      ? d.line_items.map((item) => ({
          description: item?.description ?? '',
          quantity: item?.quantity ?? '',
          unit_price: item?.unit_price ?? '',
          amount: item?.amount ?? '',
        }))
      : [],
  };
}

function toPayload(form) {
  const parseNum = (v) => {
    if (v === '' || v === null || v === undefined) return null;
    const n = Number(v);
    return Number.isNaN(n) ? v : n;
  };
  const parseNullableStr = (v) => (v === '' || v === undefined ? null : v);
  return {
    invoice_number: parseNullableStr(form.invoice_number),
    invoice_date: parseNullableStr(form.invoice_date),
    supplier_name: parseNullableStr(form.supplier_name),
    customer_name: parseNullableStr(form.customer_name),
    currency: parseNullableStr(form.currency),
    subtotal: parseNum(form.subtotal),
    tax: parseNum(form.tax),
    total: parseNum(form.total),
    line_items: (form.line_items || []).map((li) => ({
      description: li.description ?? '',
      quantity: parseNum(li.quantity),
      unit_price: parseNum(li.unit_price),
      amount: parseNum(li.amount),
    })),
  };
}

export default function Inspector({ doc, loading, onSave, onRetry, onDelete, onClose }) {
  const [tab, setTab] = useState('form');
  const [form, setForm] = useState(EMPTY_DATA);
  const [rawJson, setRawJson] = useState('{}');
  const [jsonError, setJsonError] = useState('');
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (doc) {
      setForm(toFormState(doc.data));
      setRawJson(JSON.stringify(doc.data || {}, null, 2));
      setJsonError('');
    }
  }, [doc?.id, doc?.updated_at]);

  if (loading) {
    return (
      <div className="panel inspector-panel">
        <div className="empty-state">
          <RefreshCw size={26} className="spin" />
          <p>Loading document details...</p>
        </div>
      </div>
    );
  }

  if (!doc) {
    return (
      <div className="panel inspector-panel">
        <div className="empty-state">
          <div className="empty-icon-wrap">
            <FileText size={28} />
          </div>
          <h3>Select a document to inspect</h3>
          <p>Review extracted invoice fields, line items, validation alerts, source text, and full processing history.</p>
        </div>
      </div>
    );
  }

  const updateField = (key, val) => {
    const next = { ...form, [key]: val };
    setForm(next);
    setRawJson(JSON.stringify(toPayload(next), null, 2));
    setJsonError('');
  };

  const updateLineItem = (idx, key, val) => {
    const nextItems = form.line_items.map((item, i) => (i === idx ? { ...item, [key]: val } : item));
    updateField('line_items', nextItems);
  };

  const addLineItem = () => {
    updateField('line_items', [...form.line_items, { description: '', quantity: '', unit_price: '', amount: '' }]);
  };

  const removeLineItem = (idx) => {
    updateField('line_items', form.line_items.filter((_, i) => i !== idx));
  };

  const handleJsonChange = (text) => {
    setRawJson(text);
    try {
      const parsed = JSON.parse(text);
      if (parsed && typeof parsed === 'object' && !Array.isArray(parsed)) {
        setForm(toFormState(parsed));
        setJsonError('');
      } else {
        setJsonError('Root JSON value must be an object.');
      }
    } catch (e) {
      setJsonError(e.message);
    }
  };

  const handleSave = async () => {
    if (tab === 'json' && jsonError) return;
    setSaving(true);
    try {
      const payload = tab === 'json' ? JSON.parse(rawJson) : toPayload(form);
      await onSave(doc.id, payload);
    } finally {
      setSaving(false);
    }
  };

  const conf = doc.confidence || {};
  const issues = doc.issues || [];
  const errorCount = issues.filter((i) => (i.severity || 'error') === 'error').length;
  const warnCount = issues.length - errorCount;
  const fileUrl = apiUrl(`/documents/${doc.id}/file`);
  const isImage = ['png', 'jpg', 'jpeg'].includes((doc.filename.split('.').pop() || '').toLowerCase());
  const isPdf = doc.filename.toLowerCase().endsWith('.pdf');

  return (
    <div className="panel inspector-panel">
      <div className="inspector-header">
        <div className="inspector-title">
          <div className="doc-badge-row">
            <span className={`pill pill-${doc.status}`}>{doc.status}</span>
            <span className="meta-chip">{(doc.file_type || 'doc').toUpperCase()}</span>
            {doc.is_scanned && <span className="meta-chip chip-teal">OCR</span>}
            <span className="meta-chip">{doc.extraction_method || 'heuristic'}</span>
          </div>
          <h3 title={doc.filename}>{doc.filename}</h3>
          <p className="muted-sm">
            {formatBytes(doc.file_size_bytes)}
            {doc.page_count > 0 ? ` · ${doc.page_count} page${doc.page_count > 1 ? 's' : ''}` : ''}
            {doc.sheet_count > 0 ? ` · ${doc.sheet_count} sheet${doc.sheet_count > 1 ? 's' : ''}` : ''}
            {doc.duration_ms > 0 ? ` · ${doc.duration_ms.toFixed(0)} ms` : ''}
            {` · Attempt #${doc.attempts || 1}`}
          </p>
        </div>
        {onClose && (
          <button className="icon-btn" onClick={onClose} aria-label="Close inspector">
            <X size={18} />
          </button>
        )}
      </div>

      {doc.error && (
        <div className="alert-box alert-error">
          <ShieldAlert size={16} />
          <div>
            <strong>Processing Error</strong>
            <p>{doc.error}</p>
          </div>
        </div>
      )}

      {/* Quick Issue Banner */}
      {issues.length > 0 ? (
        <div className={`alert-box ${errorCount > 0 ? 'alert-warn' : 'alert-info'}`}>
          <AlertTriangle size={16} />
          <div>
            <strong>
              {errorCount > 0 ? `${errorCount} validation error(s)` : ''}
              {errorCount > 0 && warnCount > 0 ? ' · ' : ''}
              {warnCount > 0 ? `${warnCount} warning(s)` : ''}
            </strong>
            <p>Review flagged fields in the Validation tab or edit directly below.</p>
          </div>
        </div>
      ) : doc.status === 'completed' ? (
        <div className="alert-box alert-success">
          <CheckCircle2 size={16} />
          <span>All financial validation checks passed.</span>
        </div>
      ) : null}

      <div className="subtabs">
        <button className={tab === 'form' ? 'active' : ''} onClick={() => setTab('form')}>
          Fields &amp; Items
        </button>
        <button className={tab === 'validation' ? 'active' : ''} onClick={() => setTab('validation')}>
          Validation ({issues.length})
        </button>
        <button className={tab === 'source' ? 'active' : ''} onClick={() => setTab('source')}>
          Source / OCR
        </button>
        <button className={tab === 'json' ? 'active' : ''} onClick={() => setTab('json')}>
          <Code2 size={13} /> JSON
        </button>
        <button className={tab === 'history' ? 'active' : ''} onClick={() => setTab('history')}>
          <HistoryIcon size={13} /> History
        </button>
      </div>

      <div className="inspector-body">
        {tab === 'form' && (
          <>
            <div className="form-grid">
              {[
                ['invoice_number', 'Invoice Number', 'text'],
                ['invoice_date', 'Invoice Date', 'text'],
                ['supplier_name', 'Supplier / Vendor', 'text'],
                ['customer_name', 'Customer / Bill To', 'text'],
                ['currency', 'Currency', 'text'],
                ['subtotal', 'Subtotal', 'number'],
                ['tax', 'Tax / VAT', 'number'],
                ['total', 'Total Amount', 'number'],
              ].map(([key, label, type]) => (
                <div className="field-group" key={key}>
                  <label>
                    <span>{label}</span>
                    {conf[key] && (
                      <span className={`conf-dot conf-${conf[key]}`} title={`Extraction confidence: ${conf[key]}`}>
                        {conf[key]}
                      </span>
                    )}
                  </label>
                  <input
                    type={type}
                    step={type === 'number' ? '0.01' : undefined}
                    value={form[key]}
                    placeholder="Not detected (null)"
                    onChange={(e) => updateField(key, e.target.value)}
                  />
                </div>
              ))}
            </div>

            <div className="line-items-head">
              <h4>Line Items ({form.line_items.length})</h4>
              <button className="btn-ghost-sm" type="button" onClick={addLineItem}>
                <Plus size={14} /> Add Item
              </button>
            </div>

            {form.line_items.length > 0 ? (
              <div className="line-items-wrap">
                <table className="mini-table">
                  <thead>
                    <tr>
                      <th>Description</th>
                      <th style={{ width: 68 }}>Qty</th>
                      <th style={{ width: 88 }}>Unit Price</th>
                      <th style={{ width: 88 }}>Amount</th>
                      <th style={{ width: 32 }} />
                    </tr>
                  </thead>
                  <tbody>
                    {form.line_items.map((item, idx) => (
                      <tr key={idx}>
                        <td>
                          <input
                            value={item.description}
                            onChange={(e) => updateLineItem(idx, 'description', e.target.value)}
                            placeholder="Description"
                          />
                        </td>
                        <td>
                          <input
                            type="number"
                            step="any"
                            value={item.quantity}
                            onChange={(e) => updateLineItem(idx, 'quantity', e.target.value)}
                            placeholder="0"
                          />
                        </td>
                        <td>
                          <input
                            type="number"
                            step="0.01"
                            value={item.unit_price}
                            onChange={(e) => updateLineItem(idx, 'unit_price', e.target.value)}
                            placeholder="0.00"
                          />
                        </td>
                        <td>
                          <input
                            type="number"
                            step="0.01"
                            value={item.amount}
                            onChange={(e) => updateLineItem(idx, 'amount', e.target.value)}
                            placeholder="0.00"
                          />
                        </td>
                        <td>
                          <button
                            className="icon-btn danger"
                            type="button"
                            onClick={() => removeLineItem(idx)}
                            aria-label="Remove item"
                          >
                            <Trash2 size={14} />
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <div className="empty-inline">No line items extracted for this document.</div>
            )}

            <div className="total-summary-bar">
              <span>Computed Total</span>
              <strong>{formatMoney(form.total, form.currency)}</strong>
            </div>
          </>
        )}

        {tab === 'validation' && (
          <div className="issues-stack">
            {issues.length === 0 ? (
              <div className="empty-inline ok">
                <CheckCircle2 size={16} /> No validation errors or warnings found.
              </div>
            ) : (
              issues.map((issue, idx) => (
                <div
                  key={idx}
                  className={`issue-card ${issue.severity === 'warning' ? 'warning' : 'error'}`}
                >
                  <div className="issue-card-top">
                    <span className="issue-code">{issue.code}</span>
                    <span className="issue-field">{issue.field}</span>
                  </div>
                  <p>{issue.message}</p>
                </div>
              ))
            )}
          </div>
        )}

        {tab === 'source' && (
          <div className="source-tab">
            <div className="source-toolbar">
              <a href={fileUrl} target="_blank" rel="noreferrer" className="btn-outline-sm">
                <Download size={14} /> Open / Download Original
              </a>
            </div>
            {isImage && (
              <div className="source-preview-box">
                <img src={fileUrl} alt={doc.filename} />
              </div>
            )}
            {isPdf && (
              <div className="source-preview-box pdf">
                <iframe src={fileUrl} title={doc.filename} />
              </div>
            )}
            <label className="section-label">Extracted Text ({doc.text_preview?.length || 0} chars preview)</label>
            <pre className="extracted-pre">{doc.text_preview || 'No extracted text available.'}</pre>
          </div>
        )}

        {tab === 'json' && (
          <div>
            {jsonError && <div className="alert-box alert-error compact">{jsonError}</div>}
            <textarea
              className="json-editor"
              value={rawJson}
              onChange={(e) => handleJsonChange(e.target.value)}
              rows={15}
              spellCheck={false}
            />
          </div>
        )}

        {tab === 'history' && (
          <div className="timeline">
            {(doc.history || []).length === 0 ? (
              <div className="empty-inline">No history events recorded.</div>
            ) : (
              (doc.history || []).map((ev, idx) => (
                <div className="timeline-item" key={idx}>
                  <div className="timeline-dot" />
                  <div className="timeline-content">
                    <div className="timeline-head">
                      <strong>{ev.event.replaceAll('_', ' ')}</strong>
                      <span>
                        <Clock size={11} /> {formatDateTime(ev.timestamp)}
                      </span>
                    </div>
                    {ev.detail && <p className="timeline-detail">{ev.detail}</p>}
                  </div>
                </div>
              ))
            )}
          </div>
        )}
      </div>

      <div className="inspector-footer">
        <button
          className="btn-primary"
          disabled={saving || (tab === 'json' && Boolean(jsonError))}
          onClick={handleSave}
        >
          <Save size={15} /> {saving ? 'Saving...' : 'Save Corrections'}
        </button>
        <div className="inspector-footer-right">
          {doc.status === 'failed' ? (
            <button className="btn-outline" onClick={() => onRetry(doc.id, false)}>
              <RefreshCw size={15} /> Retry
            </button>
          ) : (
            <button className="btn-outline" onClick={() => onRetry(doc.id, true)} title="Re-run extraction pipeline">
              <RefreshCw size={15} /> Reprocess
            </button>
          )}
          <button
            className="btn-danger-outline"
            onClick={() => onDelete(doc.id, doc.filename)}
            title="Delete document"
          >
            <Trash2 size={15} />
          </button>
        </div>
      </div>
    </div>
  );
}
