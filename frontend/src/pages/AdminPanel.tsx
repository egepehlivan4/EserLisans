import { useCallback, useEffect, useState } from 'react';
import { DashboardLayout } from '../components/DashboardLayout';
import { AuditLogSection } from '../components/AuditLogSection';
import { apiFetch, downloadAuthenticatedFile } from '../api/client';
import type {
  ApprovalStatus,
  ExpireLicensesResponse,
  LicenseReportRow,
  Organization,
} from '../types';
import {
  APPROVAL_STATUS_META,
  INTENDED_USE_LABELS,
  REQUEST_STATUS_META,
  formatDate,
  formatMoney,
} from '../utils/format';

type AdminTab = 'orgs' | 'reports' | 'audit';

export function AdminPanel() {
  const [activeTab, setActiveTab] = useState<AdminTab>('orgs');

  // Yayınevleri
  const [publishers, setPublishers] = useState<Organization[]>([]);
  const [statusFilter, setStatusFilter] = useState<'all' | ApprovalStatus>('all');
  const [loadingOrgs, setLoadingOrgs] = useState(true);
  const [rejectingOrgId, setRejectingOrgId] = useState<number | null>(null);
  const [rejectionReason, setRejectionReason] = useState('');

  // Lisans raporları
  const [reports, setReports] = useState<LicenseReportRow[]>([]);
  const [loadingReports, setLoadingReports] = useState(false);

  const [feedback, setFeedback] = useState('');
  const [error, setError] = useState('');

  const loadPublishers = useCallback(async () => {
    setLoadingOrgs(true);
    setError('');
    try {
      const qs =
        statusFilter === 'all' ? '' : `?approval_status=${statusFilter}`;
      const data = await apiFetch<Organization[]>(`/api/admin/publishers${qs}`);
      setPublishers(data);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : 'Yayınevleri yüklenemedi.'
      );
    } finally {
      setLoadingOrgs(false);
    }
  }, [statusFilter]);

  const loadReports = useCallback(async () => {
    setLoadingReports(true);
    setError('');
    try {
      const data = await apiFetch<LicenseReportRow[]>('/api/reports/licenses');
      setReports(data);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : 'Lisans raporları yüklenemedi.'
      );
    } finally {
      setLoadingReports(false);
    }
  }, []);

  useEffect(() => {
    loadPublishers();
  }, [loadPublishers]);

  useEffect(() => {
    if (activeTab === 'reports') {
      loadReports();
    }
  }, [activeTab, loadReports]);

  const handleApprove = async (org: Organization) => {
    setError('');
    setFeedback('');
    try {
      const updated = await apiFetch<Organization>(
        `/api/admin/publishers/${org.id}/review`,
        {
          method: 'POST',
          body: JSON.stringify({ decision: 'approved' }),
        }
      );
      setPublishers((prev) =>
        prev.map((p) => (p.id === updated.id ? updated : p))
      );
      setFeedback(`"${updated.name}" yayınevi hesabı onaylandı.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Onay işlemi başarısız.');
    }
  };

  const handleReject = async (org: Organization) => {
    if (!rejectionReason.trim()) {
      setError('Reddetme işleminde gerekçe belirtilmesi zorunludur.');
      return;
    }
    setError('');
    setFeedback('');
    try {
      const updated = await apiFetch<Organization>(
        `/api/admin/publishers/${org.id}/review`,
        {
          method: 'POST',
          body: JSON.stringify({
            decision: 'rejected',
            rejection_reason: rejectionReason.trim(),
          }),
        }
      );
      setPublishers((prev) =>
        prev.map((p) => (p.id === updated.id ? updated : p))
      );
      setRejectingOrgId(null);
      setRejectionReason('');
      setFeedback(`"${updated.name}" başvurusu reddedildi.`);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : 'Reddetme işlemi başarısız.'
      );
    }
  };

  const handleExpireOverdue = async () => {
    setError('');
    setFeedback('');
    try {
      const res = await apiFetch<ExpireLicensesResponse>(
        '/api/licenses/expire-overdue',
        { method: 'POST' }
      );
      setFeedback(
        `Süre kontrolü tamamlandı: ${res.expired_count} lisans süresi doldu olarak güncellendi, ${res.reminded_count} lisans için hatırlatma kaydı oluşturuldu.`
      );
      loadReports();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Kontrol çalıştırılamadı.');
    }
  };

  const handleExportCsv = async () => {
    try {
      await downloadAuthenticatedFile(
        '/api/reports/licenses/export',
        'eserlisans_tum_lisanslar.csv'
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : 'CSV indirilemedi.');
    }
  };

  const pendingCount = publishers.filter(
    (p) => p.approval_status === 'pending'
  ).length;
  const approvedCount = publishers.filter(
    (p) => p.approval_status === 'approved'
  ).length;
  const totalCommission = reports.reduce(
    (sum, r) => sum + Number(r.platform_commission || 0),
    0
  );

  return (
    <DashboardLayout title="Sistem Yöneticisi Paneli">
      <div className="stats-grid">
        <div className="stat-card accent-amber">
          <div className="stat-label">Onay Bekleyen Yayınevi</div>
          <div className="stat-value">{pendingCount}</div>
        </div>
        <div className="stat-card accent-sage">
          <div className="stat-label">Onaylı Yayınevi</div>
          <div className="stat-value">{approvedCount}</div>
        </div>
        <div className="stat-card accent-indigo">
          <div className="stat-label">Toplam Platform Komisyonu (%15)</div>
          <div className="stat-value">{formatMoney(totalCommission)}</div>
        </div>
      </div>

      <nav className="tabs" aria-label="Sistem yöneticisi sekmeleri">
        <button
          type="button"
          className={`tab-btn ${activeTab === 'orgs' ? 'active' : ''}`}
          onClick={() => setActiveTab('orgs')}
        >
          Yayınevi Onayları ({pendingCount})
        </button>
        <button
          type="button"
          className={`tab-btn ${activeTab === 'reports' ? 'active' : ''}`}
          onClick={() => setActiveTab('reports')}
        >
          Platform Lisans Raporları
        </button>
        <button
          type="button"
          className={`tab-btn ${activeTab === 'audit' ? 'active' : ''}`}
          onClick={() => setActiveTab('audit')}
        >
          Denetim Günlüğü (Audit Log)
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

      {activeTab === 'orgs' && (
        <section className="card">
          <div className="card-header-row">
            <div>
              <h2>Yayınevi Kurum Doğrulama</h2>
              <p className="muted-text">
                Belge yüklemesi olmadan kurum metin bilgileri üzerinden doğrulama yapılır.
              </p>
            </div>
            <select
              aria-label="Durum filtresi"
              value={statusFilter}
              onChange={(e) =>
                setStatusFilter(e.target.value as 'all' | ApprovalStatus)
              }
              style={{
                padding: '0.5rem 0.75rem',
                borderRadius: 8,
                border: '1px solid var(--border)',
              }}
            >
              <option value="all">Tüm Durumlar</option>
              <option value="pending">Onay Bekleyenler</option>
              <option value="approved">Onaylananlar</option>
              <option value="rejected">Reddedilenler</option>
            </select>
          </div>

          {loadingOrgs ? (
            <p className="muted-text">Yayınevleri yükleniyor...</p>
          ) : publishers.length === 0 ? (
            <div className="empty-state">Kayıtlı yayınevi bulunamadı.</div>
          ) : (
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Yayınevi Adı</th>
                    <th>Kurumsal E-posta</th>
                    <th>Vergi / MERSİS No</th>
                    <th>Başvuru Tarihi</th>
                    <th>Durum</th>
                    <th>İşlem</th>
                  </tr>
                </thead>
                <tbody>
                  {publishers.map((org) => {
                    const meta = APPROVAL_STATUS_META[org.approval_status];
                    return (
                      <tr key={org.id}>
                        <td>
                          <strong>{org.name}</strong>
                          {org.rejection_reason && (
                            <div
                              style={{
                                fontSize: '0.8rem',
                                color: 'var(--rose-text)',
                                marginTop: 4,
                              }}
                            >
                              Ret Gerekçesi: {org.rejection_reason}
                            </div>
                          )}
                          {rejectingOrgId === org.id && (
                            <div className="sub-panel">
                              <div className="form-group">
                                <label htmlFor={`rej-${org.id}`}>
                                  Reddetme Gerekçesi (Zorunlu)
                                </label>
                                <input
                                  id={`rej-${org.id}`}
                                  type="text"
                                  value={rejectionReason}
                                  onChange={(e) =>
                                    setRejectionReason(e.target.value)
                                  }
                                  placeholder="Örn: Vergi numarası doğrulanamadı."
                                />
                              </div>
                              <div className="action-group">
                                <button
                                  type="button"
                                  className="btn-danger"
                                  onClick={() => handleReject(org)}
                                >
                                  Reddi Onayla
                                </button>
                                <button
                                  type="button"
                                  className="btn-secondary"
                                  onClick={() => {
                                    setRejectingOrgId(null);
                                    setRejectionReason('');
                                  }}
                                >
                                  Vazgeç
                                </button>
                              </div>
                            </div>
                          )}
                        </td>
                        <td>{org.corporate_email}</td>
                        <td>
                          <code className="code-pill">
                            {org.tax_or_mersis_no}
                          </code>
                        </td>
                        <td>{formatDate(org.created_at)}</td>
                        <td>
                          <span className={`status-badge ${meta.badge}`}>
                            {meta.label}
                          </span>
                        </td>
                        <td>
                          <div className="action-group">
                            {org.approval_status !== 'approved' && (
                              <button
                                type="button"
                                className="btn-success"
                                onClick={() => handleApprove(org)}
                              >
                                Onayla
                              </button>
                            )}
                            {org.approval_status !== 'rejected' && (
                              <button
                                type="button"
                                className="btn-danger"
                                onClick={() => {
                                  setRejectingOrgId(org.id);
                                  setRejectionReason('');
                                }}
                              >
                                Reddet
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

      {activeTab === 'reports' && (
        <section className="card">
          <div className="card-header-row">
            <div>
              <h2>Platform Geneli Lisans ve Gelir Raporu</h2>
              <p className="muted-text">
                Tüm lisans taleplerini, platform komisyonlarını ve süre durumlarını izleyin.
              </p>
            </div>
            <div className="action-group">
              <button
                type="button"
                className="btn-soft"
                onClick={handleExpireOverdue}
              >
                Süresi Dolanları Kontrol Et
              </button>
              <button
                type="button"
                className="btn-primary"
                onClick={handleExportCsv}
              >
                CSV Olarak İndir
              </button>
            </div>
          </div>

          {loadingReports ? (
            <p className="muted-text">Rapor yükleniyor...</p>
          ) : reports.length === 0 ? (
            <div className="empty-state">Henüz lisans kaydı bulunmuyor.</div>
          ) : (
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Lisans No</th>
                    <th>Eser / ISBN</th>
                    <th>Amaç</th>
                    <th>Durum</th>
                    <th>Bedel</th>
                    <th>Platform Payı</th>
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
                        <td>{INTENDED_USE_LABELS[row.intended_use]}</td>
                        <td>
                          <span className={`status-badge ${meta.badge}`}>
                            {meta.label}
                          </span>
                        </td>
                        <td>{formatMoney(row.fee_amount, row.currency)}</td>
                        <td>
                          {formatMoney(row.platform_commission, row.currency)}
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
      )}

      {activeTab === 'audit' && (
        <AuditLogSection
          title="Sistem Geneli Denetim Günlüğü"
          subtitle="Tüm kullanıcı rollerine ait değiştirilemez işlem kayıtları."
        />
      )}
    </DashboardLayout>
  );
}