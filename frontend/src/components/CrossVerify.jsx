import React from 'react';
import { AlertTriangle, CheckCircle2, GitCompare, RefreshCw } from 'lucide-react';
import { formatMoney } from '../api';

export default function CrossVerify({ data, loading, onRefresh, onInspect }) {
  if (loading && !data) {
    return (
      <div className="panel">
        <div className="empty-state">
          <RefreshCw size={24} className="spin" />
          <p>Running PDF ↔ PDF and PDF ↔ Excel/CSV reconciliation...</p>
        </div>
      </div>
    );
  }

  const pairs = data?.pairs || [];

  return (
    <div className="cross-verify-view">
      <div className="stats-grid compact">
        <div className="stat-card">
          <span className="stat-label">Invoice Groups</span>
          <strong className="stat-value">{data?.total_invoice_groups ?? 0}</strong>
          <span className="stat-sub">Unique invoice numbers</span>
        </div>
        <div className="stat-card">
          <span className="stat-label">Pairs Compared</span>
          <strong className="stat-value">{data?.total_pairs_checked ?? 0}</strong>
          <span className="stat-sub">Across PDF, Excel, CSV, Image</span>
        </div>
        <div className="stat-card tone-emerald">
          <span className="stat-label">Matched Pairs</span>
          <strong className="stat-value">{data?.matched_pairs ?? 0}</strong>
          <span className="stat-sub">Totals &amp; metadata agree</span>
        </div>
        <div className="stat-card tone-amber">
          <span className="stat-label">Discrepancies</span>
          <strong className="stat-value">{data?.discrepancy_pairs ?? 0}</strong>
          <span className="stat-sub">Requires manual reconciliation</span>
        </div>
      </div>

      <div className="panel">
        <div className="panel-head">
          <div>
            <h2>Cross-Verification Matrix</h2>
            <p>Automatically compares matching invoice numbers across PDF ↔ PDF, PDF ↔ Excel/CSV, and scanned images.</p>
          </div>
          <button className="btn-outline" onClick={onRefresh}>
            <RefreshCw size={15} /> Re-verify
          </button>
        </div>

        {pairs.length === 0 ? (
          <div className="empty-state">
            <div className="empty-icon-wrap">
              <GitCompare size={28} />
            </div>
            <h3>No multi-source invoice pairs yet</h3>
            <p>
              Upload two documents sharing the same invoice number (for example, a PDF invoice and a matching Excel/CSV ledger)
              to automatically cross-verify totals, taxes, suppliers, and dates.
            </p>
          </div>
        ) : (
          <div className="cv-list">
            {pairs.map((pair, idx) => (
              <div className={`cv-card ${pair.status}`} key={idx}>
                <div className="cv-card-head">
                  <div className="cv-title">
                    {pair.status === 'matched' ? (
                      <CheckCircle2 size={18} className="text-emerald" />
                    ) : (
                      <AlertTriangle size={18} className="text-amber" />
                    )}
                    <strong>{pair.invoice_number}</strong>
                    <span className="meta-chip">{pair.pair_type}</span>
                  </div>
                  <span className={`pill pill-${pair.status === 'matched' ? 'completed' : 'review'}`}>
                    {pair.status === 'matched' ? 'Matched' : `${pair.differences.length} Discrepancy`}
                  </span>
                </div>

                <div className="cv-sources">
                  <button className="cv-doc" onClick={() => onInspect(pair.doc_a.id)}>
                    <span className="meta-chip">{pair.doc_a.file_type.toUpperCase()}</span>
                    <span className="cv-doc-name">{pair.doc_a.filename}</span>
                    <strong>{formatMoney(pair.doc_a.total, pair.doc_a.currency)}</strong>
                  </button>
                  <span className="cv-vs">vs</span>
                  <button className="cv-doc" onClick={() => onInspect(pair.doc_b.id)}>
                    <span className="meta-chip">{pair.doc_b.file_type.toUpperCase()}</span>
                    <span className="cv-doc-name">{pair.doc_b.filename}</span>
                    <strong>{formatMoney(pair.doc_b.total, pair.doc_b.currency)}</strong>
                  </button>
                </div>

                {pair.differences.length > 0 && (
                  <div className="cv-diffs">
                    {pair.differences.map((diff, j) => (
                      <div className="cv-diff-row" key={j}>
                        <span className="cv-diff-field">{diff.field}</span>
                        <span>A: <strong>{diff.source_a}</strong></span>
                        <span>B: <strong>{diff.source_b}</strong></span>
                        {diff.difference && <span className="cv-diff-delta">Δ {diff.difference}</span>}
                      </div>
                    ))}
                  </div>
                )}
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
