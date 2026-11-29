import { useCallback, useEffect, useState } from 'react';
import { apiFetch } from '../api/client';
import type { AuditLog } from '../types';
import { formatDateTime } from '../utils/format';

interface AuditLogSectionProps {
  title?: string;
  subtitle?: string;
}

export function AuditLogSection({
  title = 'İşlem Geçmişi (Denetim Günlüğü)',
  subtitle = 'Tüm kritik işlemler değiştirilemez (ekleme-sadece) olarak kaydedilir.',
}: AuditLogSectionProps) {
  const [logs, setLogs] = useState<AuditLog[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [entityFilter, setEntityFilter] = useState('');
  const [searchText, setSearchText] = useState('');

  const loadLogs = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const params = new URLSearchParams({ limit: '150' });
      if (entityFilter) params.set('entity_type', entityFilter);
      const data = await apiFetch<AuditLog[]>(
        `/api/audit-logs?${params.toString()}`
      );
      setLogs(data);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : 'İşlem geçmişi yüklenemedi.'
      );
    } finally {
      setLoading(false);
    }
  }, [entityFilter]);

  useEffect(() => {
    loadLogs();
  }, [loadLogs]);

  const filtered = logs.filter((log) => {
    if (!searchText.trim()) return true;
    const q = searchText.toLowerCase();
    return (
      log.action.toLowerCase().includes(q) ||
      log.entity_type.toLowerCase().includes(q) ||
      JSON.stringify(log.new_value ?? {}).toLowerCase().includes(q)
    );
  });

  return (
    <section className="card">
      <div className="card-header-row">
        <div>
          <h2>{title}</h2>
          <p className="muted-text">{subtitle}</p>
        </div>
        <button type="button" className="btn-secondary" onClick={loadLogs}>
          Yenile
        </button>
      </div>

      <div className="toolbar">
        <input
          type="search"
          aria-label="İşlem geçmişinde ara"
          placeholder="İşlem kodu veya detay ara (ör. payment, work)..."
          value={searchText}
          onChange={(e) => setSearchText(e.target.value)}
        />
        <select
          aria-label="Varlık türü filtresi"
          value={entityFilter}
          onChange={(e) => setEntityFilter(e.target.value)}
        >
          <option value="">Tüm Varlıklar</option>
          <option value="user">Kullanıcı</option>
          <option value="organization">Kurum</option>
          <option value="work">Eser</option>
          <option value="license_terms">Lisans Koşulu</option>
          <option value="license_request">Lisans Talebi</option>
          <option value="payment">Ödeme</option>
          <option value="usage_report">Kullanım Raporu</option>
        </select>
      </div>

      {error && (
        <div className="error-box" role="alert">
          {error}
        </div>
      )}

      {loading ? (
        <p className="muted-text">İşlem geçmişi yükleniyor...</p>
      ) : filtered.length === 0 ? (
        <div className="empty-state">Gösterilecek işlem kaydı bulunamadı.</div>
      ) : (
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>#</th>
                <th>Zaman</th>
                <th>İşlem</th>
                <th>Varlık</th>
                <th>Yeni Değer / Detay</th>
                <th>IP</th>
              </tr>
            </thead>
            <tbody>
              {filtered.map((log) => (
                <tr key={log.id}>
                  <td>#{log.id}</td>
                  <td style={{ whiteSpace: 'nowrap' }}>
                    {formatDateTime(log.occurred_at)}
                  </td>
                  <td>
                    <code className="code-pill">{log.action}</code>
                  </td>
                  <td>
                    {log.entity_type}
                    {log.entity_id ? ` #${log.entity_id}` : ''}
                  </td>
                  <td className="json-cell">
                    {log.new_value
                      ? Object.entries(log.new_value)
                          .map(([k, v]) => `${k}: ${String(v)}`)
                          .join(' · ')
                      : '—'}
                  </td>
                  <td style={{ whiteSpace: 'nowrap' }}>
                    {log.ip_address ?? '—'}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}