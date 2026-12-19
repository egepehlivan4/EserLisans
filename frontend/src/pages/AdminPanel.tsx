import { useCallback, useEffect, useState } from 'react';
import { DashboardLayout } from '../components/DashboardLayout';
import { AuditLogSection } from '../components/AuditLogSection';
import { apiFetch } from '../api/client';
import type { AccountListItem } from '../types';
import { ROLE_LABELS } from '../utils/format';

type AdminTab = 'accounts' | 'audit';

// Sistem Yöneticisi yalnızca hesap listesini ve işlem geçmişini görür (BR-10, UC-03).
export function AdminPanel() {
  const [activeTab, setActiveTab] = useState<AdminTab>('accounts');
  const [accounts, setAccounts] = useState<AccountListItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [editingId, setEditingId] = useState<number | null>(null);
  const [reason, setReason] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [feedback, setFeedback] = useState('');
  const [error, setError] = useState('');

  const loadAccounts = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      setAccounts(await apiFetch<AccountListItem[]>('/api/admin/accounts'));
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Hesaplar yüklenemedi.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadAccounts();
  }, [loadAccounts]);

  const handleStatusChange = async (account: AccountListItem) => {
    const activate = !account.is_active;
    if (!reason.trim()) {
      setError(
        activate
          ? 'Yeniden açma gerekçesi zorunludur.'
          : 'Askıya alma gerekçesi zorunludur.'
      );
      return;
    }
    setError('');
    setFeedback('');
    setSubmitting(true);
    try {
      const updated = await apiFetch<AccountListItem>(
        `/api/admin/accounts/${account.id}/${activate ? 'reactivate' : 'suspend'}`,
        { method: 'POST', body: JSON.stringify({ reason: reason.trim() }) }
      );
      setAccounts((prev) => prev.map((a) => (a.id === updated.id ? updated : a)));
      setEditingId(null);
      setReason('');
      setFeedback(
        `${updated.first_name} ${updated.last_name} hesabı ${
          activate ? 'yeniden açıldı' : 'askıya alındı'
        }; hesap sahibine e-posta gönderildi.`
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : 'İşlem tamamlanamadı.');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <DashboardLayout
      title="Sistem Yöneticisi"
      description="Sorun bildirilen hesapları gerekçeyle askıya alın ya da yeniden açın; işlem geçmişini inceleyin."
    >
      <nav className="tabs" aria-label="Sistem yöneticisi sekmeleri">
        <button
          type="button"
          className={`tab-btn ${activeTab === 'accounts' ? 'active' : ''}`}
          onClick={() => setActiveTab('accounts')}
        >
          Hesaplar
        </button>
        <button
          type="button"
          className={`tab-btn ${activeTab === 'audit' ? 'active' : ''}`}
          onClick={() => setActiveTab('audit')}
        >
          İşlem geçmişi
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

      {activeTab === 'accounts' && (
        <section className="card">
          <h2>Hesaplar</h2>
          <p className="muted-text">
            Hesaplar kayıtla açılır. Yalnızca sorun bildirilen hesabı gerekçe yazarak askıya alın.
          </p>
          {loading ? (
            <p className="muted-text">Hesaplar yükleniyor…</p>
          ) : accounts.length === 0 ? (
            <div className="empty-state">
              Henüz kayıtlı hesap yok. Kullanıcılar kayıt olduğunda burada listelenir.
            </div>
          ) : (
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Ad Soyad</th>
                    <th>E-posta</th>
                    <th>Rol</th>
                    <th>Kurum</th>
                    <th>Vergi / MERSİS No</th>
                    <th>Durum</th>
                    <th>İşlem</th>
                  </tr>
                </thead>
                <tbody>
                  {accounts.map((a) => (
                    <tr key={a.id}>
                      <td>
                        <strong>
                          {a.first_name} {a.last_name}
                        </strong>
                        {editingId === a.id && (
                          <div className="sub-panel">
                            <div className="form-group">
                              <label htmlFor={`reason-${a.id}`}>
                                {a.is_active ? 'Askıya alma gerekçesi' : 'Yeniden açma gerekçesi'}
                              </label>
                              <input
                                id={`reason-${a.id}`}
                                type="text"
                                value={reason}
                                onChange={(e) => setReason(e.target.value)}
                                placeholder="Örn: Hatalı kurum bilgisi bildirildi."
                              />
                            </div>
                            <div className="action-group">
                              <button
                                type="button"
                                className={a.is_active ? 'btn-danger' : 'btn-success'}
                                disabled={submitting}
                                onClick={() => handleStatusChange(a)}
                              >
                                {submitting
                                  ? 'Kaydediliyor…'
                                  : a.is_active
                                    ? 'Hesabı askıya al'
                                    : 'Hesabı yeniden aç'}
                              </button>
                              <button
                                type="button"
                                className="btn-secondary"
                                onClick={() => {
                                  setEditingId(null);
                                  setReason('');
                                }}
                              >
                                Vazgeç
                              </button>
                            </div>
                          </div>
                        )}
                      </td>
                      <td>{a.email}</td>
                      <td>{ROLE_LABELS[a.role]}</td>
                      <td>{a.organization_name ?? '—'}</td>
                      <td>{a.tax_or_mersis_no ?? '—'}</td>
                      <td>
                        <span className={`status-badge ${a.is_active ? 'badge-sage' : 'badge-rose'}`}>
                          {a.is_active ? 'Aktif' : 'Askıda'}
                        </span>
                      </td>
                      <td>
                        {a.role !== 'admin' && editingId !== a.id && (
                          <button
                            type="button"
                            className={a.is_active ? 'btn-danger' : 'btn-success'}
                            onClick={() => {
                              setEditingId(a.id);
                              setReason('');
                              setError('');
                            }}
                          >
                            {a.is_active ? 'Hesabı askıya al' : 'Hesabı yeniden aç'}
                          </button>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}

      {activeTab === 'audit' && (
        <AuditLogSection
          title="İşlem geçmişi"
          subtitle="Bütün kullanıcıların değiştirilemez işlem kayıtları, en yeni başta."
        />
      )}
    </DashboardLayout>
  );
}
