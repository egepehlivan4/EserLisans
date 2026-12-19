import { useCallback, useEffect, useState } from 'react';
import { DashboardLayout } from '../components/DashboardLayout';
import { AuditLogSection } from '../components/AuditLogSection';
import { useAuth } from '../context/AuthContext';
import { apiFetch, downloadAuthenticatedFile } from '../api/client';
import type {
  LicenseReportRow,
  LicenseRequest,
  RevenueSummaryResponse,
  UsageReport,
  Work,
} from '../types';
import {
  AI_USAGE_LABELS,
  INTENDED_USE_LABELS,
  PERMISSION_LABELS,
  REQUEST_STATUS_META,
  TERMS_STATUS_META,
  WORK_STATUS_META,
  formatDate,
  formatDateTime,
  formatMoney,
} from '../utils/format';

type AuthorTab = 'works' | 'requests' | 'revenue' | 'audit';

export function AuthorPanel() {
  const { user } = useAuth();
  const [activeTab, setActiveTab] = useState<AuthorTab>('works');

  const [works, setWorks] = useState<Work[]>([]);
  const [requests, setRequests] = useState<LicenseRequest[]>([]);
  const [revenue, setRevenue] = useState<RevenueSummaryResponse | null>(null);
  const [reports, setReports] = useState<LicenseReportRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [feedback, setFeedback] = useState('');

  // Revizyon talebi kutusu
  const [revisingWorkId, setRevisingWorkId] = useState<number | null>(null);
  const [revisionComment, setRevisionComment] = useState('');
  // FR-4.4.3: isteğe bağlı önerilen yazar payı (tam sayı) ve bedel (TL)
  const [proposedShare, setProposedShare] = useState('');
  const [proposedFee, setProposedFee] = useState('');

  // Lisans talebi ret kutusu
  const [rejectingReqId, setRejectingReqId] = useState<number | null>(null);
  const [rejectComment, setRejectComment] = useState('');

  // Kullanım beyanları modalı
  const [usageModalTitle, setUsageModalTitle] = useState('');
  const [usageReports, setUsageReports] = useState<UsageReport[] | null>(null);

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const [wData, rData, revData, repData] = await Promise.all([
        apiFetch<Work[]>('/api/works'),
        apiFetch<LicenseRequest[]>('/api/license-requests'),
        apiFetch<RevenueSummaryResponse>('/api/revenue-shares'),
        apiFetch<LicenseReportRow[]>('/api/reports/licenses'),
      ]);
      setWorks(wData);
      setRequests(rData);
      setRevenue(revData);
      setReports(repData);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Veriler yüklenemedi.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  const handleTermsDecision = async (
    workId: number,
    termsId: number,
    decision: 'approved' | 'revision_requested',
    comment?: string
  ) => {
    const isRevision = decision === 'revision_requested';
    const trimmedComment = (comment || '').trim();
    if (isRevision && (trimmedComment.length < 5 || trimmedComment.length > 1000)) {
      setError('Revizyon açıklaması 5 ile 1000 karakter arasında olmalıdır.');
      return;
    }
    if (isRevision && proposedShare.trim() && !/^(100|[1-9]?\d)$/.test(proposedShare.trim())) {
      setError('Önerilen yazar payı 0 ile 100 arasında bir tam sayı olmalıdır.');
      return;
    }
    setError('');
    setFeedback('');
    try {
      const updated = await apiFetch<Work>(
        `/api/works/${workId}/terms/${termsId}/decision`,
        {
          method: 'POST',
          body: JSON.stringify({
            decision,
            comment: trimmedComment || null,
            ...(isRevision && proposedShare.trim()
              ? { proposed_author_share_pct: Number(proposedShare.trim()) }
              : {}),
            ...(isRevision && proposedFee.trim()
              ? { proposed_fee_amount: proposedFee.trim().replace(',', '.') }
              : {}),
          }),
        }
      );
      setWorks((prev) => prev.map((w) => (w.id === updated.id ? updated : w)));
      setRevisingWorkId(null);
      setRevisionComment('');
      setProposedShare('');
      setProposedFee('');
      setFeedback(
        decision === 'approved'
          ? `"${updated.title}" koşulları onaylandı.`
          : `"${updated.title}" için revizyon talebi yayınevine iletildi.`
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : 'İşlem başarısız.');
    }
  };

  // UI-4: eseri kullanıma kapatma ikinci onay ister
  const [closingWork, setClosingWork] = useState<Work | null>(null);
  const [closingBusy, setClosingBusy] = useState(false);

  const handleMarkUnavailable = async (work: Work) => {
    setError('');
    setFeedback('');
    setClosingBusy(true);
    try {
      const updated = await apiFetch<Work>(
        `/api/works/${work.id}/mark-unavailable`,
        {
          method: 'POST',
          body: JSON.stringify({
            reason: 'Yazar tarafından yapay zekâ eğitimine kapatıldı.',
          }),
        }
      );
      setWorks((prev) => prev.map((w) => (w.id === updated.id ? updated : w)));
      setFeedback(`"${updated.title}" yapay zekâ eğitimine kapatıldı.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'İşlem başarısız.');
    } finally {
      setClosingBusy(false);
      setClosingWork(null);
    }
  };

  const handleRequestDecision = async (
    reqId: number,
    decision: 'approved' | 'rejected',
    comment?: string
  ) => {
    if (decision === 'rejected' && !(comment || '').trim()) {
      setError('Reddetme kararında gerekçe belirtilmesi zorunludur.');
      return;
    }
    setError('');
    setFeedback('');
    try {
      const updated = await apiFetch<LicenseRequest>(
        `/api/license-requests/${reqId}/decision`,
        {
          method: 'POST',
          body: JSON.stringify({
            decision,
            comment: comment?.trim() || null,
          }),
        }
      );
      setRequests((prev) =>
        prev.map((r) => (r.id === updated.id ? updated : r))
      );
      setRejectingReqId(null);
      setRejectComment('');
      setFeedback(
        decision === 'approved'
          ? `#${reqId} numaralı lisans talebi onaylandı.`
          : `#${reqId} numaralı lisans talebi reddedildi.`
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Karar kaydedilemedi.');
    }
  };

  const openUsageModal = async (req: LicenseRequest) => {
    if (!req.license) return;
    setError('');
    setUsageModalTitle(`${req.work_title ?? 'Eser'} (${req.license.license_number})`);
    try {
      const data = await apiFetch<UsageReport[]>(
        `/api/licenses/${req.license.id}/usage-reports`
      );
      setUsageReports(data);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : 'Kullanım beyanları alınamadı.'
      );
    }
  };

  const handleExportCsv = async () => {
    try {
      await downloadAuthenticatedFile(
        '/api/reports/licenses/export',
        'yazar_lisans_raporu.csv'
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : 'CSV indirilemedi.');
    }
  };

  const pendingTermsCount = works.filter((w) => {
    const t = w.current_terms;
    if (!t || t.status !== 'proposed') return false;
    return !t.approvals.some((a) => a.author_id === user?.id);
  }).length;

  const pendingReqCount = requests.filter(
    (r) =>
      r.status === 'awaiting_approval' &&
      !r.approvals.some((a) => a.user_id === user?.id)
  ).length;

  return (
    <DashboardLayout title="Yazar Paneli">
      <div className="stats-grid">
        <div className="stat-card accent-indigo">
          <div className="stat-label">Benzersiz Yazar Kodunuz</div>
          <div className="stat-value" style={{ fontSize: '1.25rem' }}>
            {user?.author_code ?? '—'}
          </div>
          <div className="muted-text" style={{ marginTop: 2 }}>
            Yayınevi ile paylaşarak eserlere bağlanabilirsiniz
          </div>
        </div>
        <div className="stat-card">
          <div className="stat-label">Bağlı Eser Sayısı</div>
          <div className="stat-value">{works.length}</div>
        </div>
        <div className="stat-card accent-amber">
          <div className="stat-label">Onayınızı Bekleyenler</div>
          <div className="stat-value">{pendingTermsCount + pendingReqCount}</div>
        </div>
        <div className="stat-card accent-sage">
          <div className="stat-label">Toplam Yazar Gelir Payı</div>
          <div className="stat-value">
            {formatMoney(revenue?.total_amount ?? 0)}
          </div>
        </div>
      </div>

      <nav className="tabs" aria-label="Yazar paneli sekmeleri">
        <button
          type="button"
          className={`tab-btn ${activeTab === 'works' ? 'active' : ''}`}
          onClick={() => setActiveTab('works')}
        >
          Eserlerim & Koşul Onayları ({pendingTermsCount})
        </button>
        <button
          type="button"
          className={`tab-btn ${activeTab === 'requests' ? 'active' : ''}`}
          onClick={() => setActiveTab('requests')}
        >
          Lisans Talepleri ({pendingReqCount})
        </button>
        <button
          type="button"
          className={`tab-btn ${activeTab === 'revenue' ? 'active' : ''}`}
          onClick={() => setActiveTab('revenue')}
        >
          Gelir Payım & Raporlar
        </button>
        <button
          type="button"
          className={`tab-btn ${activeTab === 'audit' ? 'active' : ''}`}
          onClick={() => setActiveTab('audit')}
        >
          İşlem Geçmişi
        </button>
      </nav>

      {error && (
        <div className="error-box" role="alert">
          {error}
        </div>
      )}
      {feedback && (
        <div className="success-box" role="status">
          {feedback}
        </div>
      )}

      {activeTab === 'works' && (
        <section className="card">
          <h2>Eserlerim ve Teklif-Onay Süreci</h2>
          <p className="muted-text" style={{ marginBottom: '1rem' }}>
            Yayınevinin önerdiği lisans koşullarını onaylayabilir, revizyon isteyebilir veya eserinizi tek tıkla YZ eğitimine kapatabilirsiniz.
          </p>

          {loading ? (
            <p className="muted-text">Eserler yükleniyor...</p>
          ) : works.length === 0 ? (
            <div className="empty-state">
              Henüz adınıza kayıtlı bir eser bulunmuyor. Yayınevine yazar kodunuzu ({user?.author_code}) iletebilirsiniz.
            </div>
          ) : (
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Eser / Yayınevi</th>
                    <th>Teklif Edilen Koşullar</th>
                    <th>Durum</th>
                    <th>İşlem</th>
                  </tr>
                </thead>
                <tbody>
                  {works.map((w) => {
                    const wMeta = WORK_STATUS_META[w.status];
                    const t = w.current_terms;
                    const tMeta = t ? TERMS_STATUS_META[t.status] : null;
                    const alreadyVoted = Boolean(
                      t?.approvals.some((a) => a.author_id === user?.id)
                    );
                    const canDecide = t?.status === 'proposed' && !alreadyVoted;

                    return (
                      <tr key={w.id}>
                        <td>
                          <strong>{w.title}</strong>
                          <div className="muted-text">
                            ISBN: {w.isbn} · {w.publisher_name ?? 'Yayınevi'}
                          </div>
                          {revisingWorkId === w.id && t && (
                            <div className="sub-panel">
                              <div className="form-group">
                                <label htmlFor={`rev-${w.id}`}>
                                  Revizyon Talebi Açıklaması (Zorunlu)
                                </label>
                                <input
                                  id={`rev-${w.id}`}
                                  type="text"
                                  value={revisionComment}
                                  onChange={(e) =>
                                    setRevisionComment(e.target.value)
                                  }
                                  placeholder="Örn: Yazar payının %65 olmasını talep ediyorum."
                                />
                              </div>
                              <div className="form-grid">
                                <div className="form-group">
                                  <label htmlFor={`rev-share-${w.id}`}>
                                    Önerilen yazar payı (%, isteğe bağlı)
                                  </label>
                                  <input
                                    id={`rev-share-${w.id}`}
                                    type="number"
                                    min={0}
                                    max={100}
                                    step={1}
                                    value={proposedShare}
                                    onChange={(e) => setProposedShare(e.target.value)}
                                  />
                                </div>
                                <div className="form-group">
                                  <label htmlFor={`rev-fee-${w.id}`}>
                                    Önerilen lisans bedeli (TL, isteğe bağlı)
                                  </label>
                                  <input
                                    id={`rev-fee-${w.id}`}
                                    type="number"
                                    min={0}
                                    step="0.01"
                                    value={proposedFee}
                                    onChange={(e) => setProposedFee(e.target.value)}
                                  />
                                </div>
                              </div>
                              <div className="action-group">
                                <button
                                  type="button"
                                  className="btn-danger"
                                  onClick={() =>
                                    handleTermsDecision(
                                      w.id,
                                      t.id,
                                      'revision_requested',
                                      revisionComment
                                    )
                                  }
                                >
                                  Revizyon Gönder
                                </button>
                                <button
                                  type="button"
                                  className="btn-secondary"
                                  onClick={() => setRevisingWorkId(null)}
                                >
                                  Vazgeç
                                </button>
                              </div>
                            </div>
                          )}
                        </td>
                        <td>
                          {t ? (
                            <>
                              <div>
                                <strong>v{t.version_no}:</strong>{' '}
                                {PERMISSION_LABELS[t.permission_level]}
                              </div>
                              <div className="muted-text">
                                Bedel: {formatMoney(t.fee_amount, t.currency)} ·{' '}
                                {t.duration_months} ay · Yazar %{t.author_share_pct} / Yayınevi %{t.publisher_share_pct}
                              </div>
                              {tMeta && (
                                <span
                                  className={`status-badge ${tMeta.badge}`}
                                  style={{ marginTop: 4 }}
                                >
                                  {tMeta.label}
                                </span>
                              )}
                              {t.revision_note && (
                                <div className="muted-text" style={{ marginTop: 4 }}>
                                  Not: {t.revision_note}
                                </div>
                              )}
                            </>
                          ) : (
                            '—'
                          )}
                        </td>
                        <td>
                          <span className={`status-badge ${wMeta.badge}`}>
                            {wMeta.label}
                          </span>
                        </td>
                        <td>
                          <div className="action-group">
                            {canDecide && t && (
                              <>
                                <button
                                  type="button"
                                  className="btn-success"
                                  onClick={() =>
                                    handleTermsDecision(w.id, t.id, 'approved')
                                  }
                                >
                                  Onayla
                                </button>
                                <button
                                  type="button"
                                  className="btn-soft"
                                  onClick={() => {
                                    setRevisingWorkId(w.id);
                                    setRevisionComment('');
                                  }}
                                >
                                  Revizyon İste
                                </button>
                              </>
                            )}
                            {w.status !== 'unavailable' && (
                              <button
                                type="button"
                                className="btn-danger"
                                onClick={() => setClosingWork(w)}
                              >
                                Eserimi kullanıma kapat
                              </button>
                            )}
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}

      {activeTab === 'requests' && (
        <section className="card">
          <h2>Eserlerime Gelen Lisans Talepleri</h2>
          {requests.length === 0 ? (
            <div className="empty-state">Henüz lisans talebi bulunmuyor.</div>
          ) : (
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Talep / Eser</th>
                    <th>Kullanım Amacı</th>
                    <th>Bedel</th>
                    <th>Durum</th>
                    <th>İşlem</th>
                  </tr>
                </thead>
                <tbody>
                  {requests.map((req) => {
                    const meta = REQUEST_STATUS_META[req.status];
                    const iDecided = req.approvals.some(
                      (a) => a.user_id === user?.id
                    );
                    return (
                      <tr key={req.id}>
                        <td>
                          <strong>{req.work_title}</strong>
                          <div className="muted-text">
                            #{req.id} · ISBN: {req.work_isbn}
                          </div>
                          {req.license && (
                            <div style={{ marginTop: 4 }}>
                              <code className="code-pill">
                                {req.license.license_number}
                              </code>
                              {/* FR-4.9.4 */}
                              <span className="muted-text"> · {req.usage_report_count} kullanım raporu</span>
                            </div>
                          )}
                          {rejectingReqId === req.id && (
                            <div className="sub-panel">
                              <div className="form-group">
                                <label htmlFor={`aut-rej-${req.id}`}>
                                  Reddetme Gerekçesi (Zorunlu)
                                </label>
                                <input
                                  id={`aut-rej-${req.id}`}
                                  type="text"
                                  value={rejectComment}
                                  onChange={(e) =>
                                    setRejectComment(e.target.value)
                                  }
                                  placeholder="Gerekçenizi yazın..."
                                />
                              </div>
                              <div className="action-group">
                                <button
                                  type="button"
                                  className="btn-danger"
                                  onClick={() =>
                                    handleRequestDecision(
                                      req.id,
                                      'rejected',
                                      rejectComment
                                    )
                                  }
                                >
                                  Reddi Onayla
                                </button>
                                <button
                                  type="button"
                                  className="btn-secondary"
                                  onClick={() => setRejectingReqId(null)}
                                >
                                  Vazgeç
                                </button>
                              </div>
                            </div>
                          )}
                        </td>
                        <td>
                          <div>
                            <strong>
                              {INTENDED_USE_LABELS[req.intended_use]}
                            </strong>
                          </div>
                          <div className="muted-text">
                            {req.purpose_description}
                          </div>
                        </td>
                        <td>{formatMoney(req.fee_amount, req.currency)}</td>
                        <td>
                          <span className={`status-badge ${meta.badge}`}>
                            {meta.label}
                          </span>
                        </td>
                        <td>
                          <div className="action-group">
                            {req.status === 'awaiting_approval' && !iDecided && (
                              <>
                                <button
                                  type="button"
                                  className="btn-success"
                                  onClick={() =>
                                    handleRequestDecision(req.id, 'approved')
                                  }
                                >
                                  Onayla
                                </button>
                                <button
                                  type="button"
                                  className="btn-danger"
                                  onClick={() => {
                                    setRejectingReqId(req.id);
                                    setRejectComment('');
                                  }}
                                >
                                  Reddet
                                </button>
                              </>
                            )}
                            {req.license && (
                              <button
                                type="button"
                                className="btn-soft"
                                onClick={() => openUsageModal(req)}
                              >
                                Kullanım Beyanları
                              </button>
                            )}
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}

      {activeTab === 'revenue' && (
        <>
          <section className="card">
            <div className="card-header-row">
              <div>
                <h2>Yazar Lisans ve Gelir Raporum</h2>
                <p className="muted-text">
                  Aktif lisanslarınız ve %15 platform komisyonu sonrası yazar gelir paylarınız.
                </p>
              </div>
              <button
                type="button"
                className="btn-primary"
                onClick={handleExportCsv}
              >
                CSV Olarak İndir
              </button>
            </div>

            {reports.length === 0 ? (
              <div className="empty-state">Henüz lisans kaydınız bulunmuyor.</div>
            ) : (
              <div className="table-wrap">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Lisans No</th>
                      <th>Eser</th>
                      <th>Durum</th>
                      <th>Brüt Bedel</th>
                      <th>Yazar Payım</th>
                      <th>Geçerlilik</th>
                      <th>Beyan</th>
                    </tr>
                  </thead>
                  <tbody>
                    {reports.map((row) => {
                      const meta = REQUEST_STATUS_META[row.status];
                      return (
                        <tr key={row.request_id}>
                          <td>
                            {row.license_number ? (
                              <code className="code-pill">
                                {row.license_number}
                              </code>
                            ) : (
                              `#${row.request_id}`
                            )}
                          </td>
                          <td>
                            <strong>{row.work_title}</strong>
                            <div className="muted-text">{row.work_isbn}</div>
                          </td>
                          <td>
                            <span className={`status-badge ${meta.badge}`}>
                              {meta.label}
                            </span>
                          </td>
                          <td>{formatMoney(row.fee_amount, row.currency)}</td>
                          <td>
                            <strong>
                              {formatMoney(row.my_revenue_share, row.currency)}
                            </strong>
                          </td>
                          <td>
                            {row.starts_on
                              ? `${formatDate(row.starts_on)} – ${formatDate(row.ends_on)}`
                              : '—'}
                          </td>
                          <td>{row.usage_report_count}</td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </section>

          <section className="card">
            <h2>Ödeme Bazlı Yazar Paylarım</h2>
            {!revenue || revenue.items.length === 0 ? (
              <div className="empty-state">
                Henüz gelir payınız yok.
              </div>
            ) : (
              <div className="table-wrap">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Tarih</th>
                      <th>Eser</th>
                      <th>Lisans Bedeli</th>
                      <th>Pay Tutarı</th>
                    </tr>
                  </thead>
                  <tbody>
                    {revenue.items.map((item) => (
                      <tr key={item.id}>
                        <td>{formatDateTime(item.created_at)}</td>
                        <td>{item.work_title ?? '—'}</td>
                        <td>{item.fee_amount !== null ? formatMoney(item.fee_amount) : '—'}</td>
                        <td>
                          <strong>{formatMoney(item.amount)}</strong>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        </>
      )}

      {activeTab === 'audit' && <AuditLogSection />}

      {closingWork && (
        <div className="modal-backdrop" role="dialog" aria-modal="true" aria-labelledby="close-work-title">
          <div className="modal-card">
            <h2 id="close-work-title">Eseri kullanıma kapat</h2>
            <p>
              <strong>{closingWork.title}</strong> yapay zekâ eğitimine kapatılacak: arama sonuçlarından
              çıkar ve yeni lisans talebi alamaz. Mevcut aktif lisanslar süreleri bitene kadar geçerli
              kalır. Devam etmek istiyor musunuz?
            </p>
            <div className="action-group">
              <button
                type="button"
                className="btn-danger"
                disabled={closingBusy}
                onClick={() => handleMarkUnavailable(closingWork)}
              >
                {closingBusy ? 'Kapatılıyor…' : 'Evet, kullanıma kapat'}
              </button>
              <button
                type="button"
                className="btn-secondary"
                disabled={closingBusy}
                onClick={() => setClosingWork(null)}
              >
                Vazgeç
              </button>
            </div>
          </div>
        </div>
      )}

      {usageReports !== null && (
        <div className="modal-backdrop" role="dialog" aria-modal="true">
          <div className="modal-card">
            <div className="card-header-row">
              <h2>Kullanım Beyanları: {usageModalTitle}</h2>
              <button
                type="button"
                className="btn-secondary"
                onClick={() => setUsageReports(null)}
              >
                Kapat
              </button>
            </div>
            {usageReports.length === 0 ? (
              <div className="empty-state">
                Bu lisans için henüz kullanım beyanı girilmemiş.
              </div>
            ) : (
              usageReports.map((rep) => (
                <div key={rep.id} className="sub-panel">
                  <div>
                    <strong>{AI_USAGE_LABELS[rep.usage_type]}</strong>
                    {rep.model_name ? ` — ${rep.model_name}` : ''}
                  </div>
                  <div className="muted-text">
                    Dönem: {formatDate(rep.period_start)} –{' '}
                    {formatDate(rep.period_end)} · Bildirim:{' '}
                    {formatDateTime(rep.reported_at)}
                  </div>
                  <p style={{ marginTop: 6, fontSize: '0.88rem' }}>
                    {rep.description}
                  </p>
                </div>
              ))
            )}
          </div>
        </div>
      )}
    </DashboardLayout>
  );
}