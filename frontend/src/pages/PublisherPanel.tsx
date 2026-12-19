import { useCallback, useEffect, useState, type FormEvent } from 'react';
import { DashboardLayout } from '../components/DashboardLayout';
import { AuditLogSection } from '../components/AuditLogSection';
import { apiFetch, downloadAuthenticatedFile } from '../api/client';
import type {
  AuthorLookupResponse,
  IsbnLookupResponse,
  LicenseReportRow,
  LicenseRequest,
  PermissionLevel,
  RevenueSummaryResponse,
  UsageReport,
  TermsApproval,
  Work,
} from '../types';
import {
  AI_USAGE_LABELS,
  INTENDED_USE_LABELS,
  METADATA_SOURCE_LABELS,
  PERMISSION_LABELS,
  REQUEST_STATUS_META,
  TERMS_STATUS_META,
  WORK_STATUS_META,
  formatDate,
  formatDateTime,
  formatMoney,
} from '../utils/format';

type PublisherTab = 'works' | 'requests' | 'revenue' | 'audit';

interface AuthorRowForm {
  mode: 'code' | 'email';
  value: string;
  splitPercent: string;
  verifiedName?: string;
}

// Eserin güncel koşul sürümünde yazarın son revizyon talebi (FR-4.4.5)
function latestRevision(work: Work): TermsApproval | null {
  const t = work.current_terms;
  if (!t || t.status !== 'revision_requested') return null;
  const revisions = t.approvals.filter((a) => a.decision === 'revision_requested');
  return revisions.length ? revisions[revisions.length - 1] : null;
}

export function PublisherPanel() {

  const [activeTab, setActiveTab] = useState<PublisherTab>('works');
  const [works, setWorks] = useState<Work[]>([]);
  const [requests, setRequests] = useState<LicenseRequest[]>([]);
  const [revenue, setRevenue] = useState<RevenueSummaryResponse | null>(null);
  const [reports, setReports] = useState<LicenseReportRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [feedback, setFeedback] = useState('');

  // Yeni eser kayıt formu
  const [isbn, setIsbn] = useState('');
  const [isbnLookupInfo, setIsbnLookupInfo] =
    useState<IsbnLookupResponse | null>(null);
  const [lookingUpIsbn, setLookingUpIsbn] = useState(false);
  const [title, setTitle] = useState('');
  const [pubYear, setPubYear] = useState('');
  const [category, setCategory] = useState('');
  const [authors, setAuthors] = useState<AuthorRowForm[]>([
    { mode: 'code', value: '', splitPercent: '100' },
  ]);
  const [permissionLevel, setPermissionLevel] =
    useState<PermissionLevel>('academic_only');
  const [feeAmount, setFeeAmount] = useState('10000');
  const [durationMonths, setDurationMonths] = useState('36');
  const [authorSharePct, setAuthorSharePct] = useState('60');
  const [submittingWork, setSubmittingWork] = useState(false);

  // Koşul güncelleme (yeni sürüm) modalı
  const [termsModalWork, setTermsModalWork] = useState<Work | null>(null);
  const [editPerm, setEditPerm] = useState<PermissionLevel>('academic_only');
  const [editFee, setEditFee] = useState('10000');
  const [editDuration, setEditDuration] = useState('36');
  const [editAuthorShare, setEditAuthorShare] = useState('60');
  const [editNote, setEditNote] = useState('');

  // Yazar davet modalı
  const [inviteModalWork, setInviteModalWork] = useState<Work | null>(null);
  const [inviteEmail, setInviteEmail] = useState('');
  const [inviteSplit, setInviteSplit] = useState('50');

  // Lisans talebi ret kutusu
  const [rejectingReqId, setRejectingReqId] = useState<number | null>(null);
  const [rejectComment, setRejectComment] = useState('');

  // Kullanım raporları modalı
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

  const handleLookupIsbn = async () => {
    if (!isbn.trim()) return;
    setLookingUpIsbn(true);
    setError('');
    setFeedback('');
    try {
      const data = await apiFetch<IsbnLookupResponse>(
        `/api/works/isbn/${encodeURIComponent(isbn.trim())}`
      );
      setIsbnLookupInfo(data);
      setIsbn(data.isbn);
      if (data.title) setTitle(data.title);
      if (data.publication_year) setPubYear(String(data.publication_year));
      if (data.category) setCategory(data.category);
      setFeedback(
        data.found
          ? `Künye bulundu (${METADATA_SOURCE_LABELS[data.metadata_source ?? 'manual']}).`
          : 'ISBN geçerli ancak katalogda bulunamadı; başlığı elle girebilirsiniz.'
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : 'ISBN sorgulanamadı.');
    } finally {
      setLookingUpIsbn(false);
    }
  };

  const handleVerifyAuthor = async (index: number) => {
    const row = authors[index];
    if (!row.value.trim()) return;
    setError('');
    try {
      const params = new URLSearchParams();
      if (row.mode === 'code') params.set('author_code', row.value.trim());
      else params.set('email', row.value.trim());
      const res = await apiFetch<AuthorLookupResponse>(
        `/api/works/authors/lookup?${params.toString()}`
      );
      setAuthors((prev) =>
        prev.map((a, i) =>
          i === index
            ? {
                ...a,
                verifiedName: `${res.first_name} ${res.last_name} (${res.author_code})`,
              }
            : a
        )
      );
    } catch (err) {
      setAuthors((prev) =>
        prev.map((a, i) =>
          i === index
            ? {
                ...a,
                verifiedName:
                  row.mode === 'email'
                    ? 'Kayıtlı değil — kayıt sırasında davet e-postası gönderilecek'
                    : undefined,
              }
            : a
        )
      );
      if (row.mode === 'code') {
        setError(err instanceof Error ? err.message : 'Yazar bulunamadı.');
      }
    }
  };

  const handleCreateWork = async (e: FormEvent) => {
    e.preventDefault();
    setError('');
    setFeedback('');

    const totalSplit = authors.reduce(
      (acc, a) => acc + Number(a.splitPercent || 0),
      0
    );
    if (Math.abs(totalSplit - 100) > 0.001) {
      setError('Yazarların pay oranları toplamı 100 olmalıdır.');
      return;
    }

    const authorPct = Number(authorSharePct);
    const publisherPct = Number((100 - authorPct).toFixed(2));
    if (authorPct < 0 || authorPct > 100) {
      setError('Yazar gelir payı 0 ile 100 arasında olmalıdır.');
      return;
    }

    setSubmittingWork(true);
    try {
      const created = await apiFetch<Work>('/api/works', {
        method: 'POST',
        body: JSON.stringify({
          isbn: isbn.trim(),
          title: title.trim() || null,
          publication_year: pubYear.trim() ? Number(pubYear) : null,
          language_code: 'tr',
          category: category.trim() || null,
          authors: authors.map((a) => ({
            author_code: a.mode === 'code' ? a.value.trim() : null,
            email: a.mode === 'email' ? a.value.trim() : null,
            split_percent: Number(a.splitPercent),
          })),
          terms: {
            permission_level: permissionLevel,
            fee_amount: Number(feeAmount || 0),
            currency: 'TRY',
            duration_months: Number(durationMonths || 36),
            author_share_pct: authorPct,
            publisher_share_pct: publisherPct,
          },
        }),
      });
      setWorks((prev) => [created, ...prev]);
      setIsbn('');
      setTitle('');
      setPubYear('');
      setCategory('');
      setIsbnLookupInfo(null);
      setAuthors([{ mode: 'code', value: '', splitPercent: '100' }]);
      setFeedback(
        `"${created.title}" eseri kaydedildi ve yazar onayına gönderildi.`
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Eser kaydedilemedi.');
    } finally {
      setSubmittingWork(false);
    }
  };

  const openTermsModal = (work: Work) => {
    const t = work.current_terms;
    // 4.3 A1: revizyona yanıtta form yazarın önerdiği oran ve bedelle doldurulur.
    const revision = latestRevision(work);
    setTermsModalWork(work);
    setEditPerm(t?.permission_level ?? 'academic_only');
    setEditFee(String(revision?.proposed_fee_amount ?? t?.fee_amount ?? '10000'));
    setEditDuration(String(t?.duration_months ?? 36));
    setEditAuthorShare(
      String(revision?.proposed_author_share_pct ?? t?.author_share_pct ?? '60')
    );
    setEditNote('');
  };

  const handleProposeTerms = async (e: FormEvent) => {
    e.preventDefault();
    if (!termsModalWork) return;
    setError('');
    setFeedback('');

    const authorPct = Number(editAuthorShare);
    const publisherPct = Number((100 - authorPct).toFixed(2));
    try {
      const updated = await apiFetch<Work>(
        `/api/works/${termsModalWork.id}/terms`,
        {
          method: 'POST',
          body: JSON.stringify({
            permission_level: editPerm,
            fee_amount: Number(editFee || 0),
            currency: 'TRY',
            duration_months: Number(editDuration || 36),
            author_share_pct: authorPct,
            publisher_share_pct: publisherPct,
            revision_note: editNote.trim() || null,
          }),
        }
      );
      setWorks((prev) => prev.map((w) => (w.id === updated.id ? updated : w)));
      setTermsModalWork(null);
      setFeedback(
        `"${updated.title}" için yeni koşul sürümü yazar onayına iletildi.`
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Koşul güncellenemedi.');
    }
  };

  const handleInviteAuthor = async (e: FormEvent) => {
    e.preventDefault();
    if (!inviteModalWork) return;
    setError('');
    setFeedback('');
    try {
      await apiFetch(`/api/works/${inviteModalWork.id}/invitations`, {
        method: 'POST',
        body: JSON.stringify({
          email: inviteEmail.trim(),
          split_percent: Number(inviteSplit),
        }),
      });
      setInviteModalWork(null);
      setInviteEmail('');
      setFeedback('Yazar davet e-postası gönderildi.');
      loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Davet gönderilemedi.');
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
          ? `#${reqId} numaralı talep yayınevi tarafından onaylandı.`
          : `#${reqId} numaralı talep reddedildi.`
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : 'İşlem başarısız.');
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
        'yayinevi_lisans_raporu.csv'
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : 'CSV indirilemedi.');
    }
  };

  const licensableCount = works.filter((w) => w.status === 'licensable').length;
  const awaitingReqCount = requests.filter(
    (r) =>
      r.status === 'awaiting_approval' &&
      !r.approvals.some((a) => a.party === 'publisher')
  ).length;
  const numericFee = Number(feeAmount || 0);
  const numericAuthorPct = Number(authorSharePct || 0);
  const previewNet = numericFee * 0.85;

  return (
    <DashboardLayout title="Yayınevi Yetkilisi Paneli">
      <div className="stats-grid">
        <div className="stat-card">
          <div className="stat-label">Kayıtlı Eser Sayısı</div>
          <div className="stat-value">{works.length}</div>
        </div>
        <div className="stat-card accent-sage">
          <div className="stat-label">Lisanslanabilir Eser</div>
          <div className="stat-value">{licensableCount}</div>
        </div>
        <div className="stat-card accent-amber">
          <div className="stat-label">Onay Bekleyen Talep</div>
          <div className="stat-value">{awaitingReqCount}</div>
        </div>
        <div className="stat-card accent-indigo">
          <div className="stat-label">Toplam Yayınevi Geliri</div>
          <div className="stat-value">
            {formatMoney(revenue?.total_amount ?? 0)}
          </div>
        </div>
      </div>

      <nav className="tabs" aria-label="Yayınevi sekmeleri">
        <button
          type="button"
          className={`tab-btn ${activeTab === 'works' ? 'active' : ''}`}
          onClick={() => setActiveTab('works')}
        >
          Eserlerim ({works.length})
        </button>
        <button
          type="button"
          className={`tab-btn ${activeTab === 'requests' ? 'active' : ''}`}
          onClick={() => setActiveTab('requests')}
        >
          Lisans Talepleri ({awaitingReqCount} Bekleyen)
        </button>
        <button
          type="button"
          className={`tab-btn ${activeTab === 'revenue' ? 'active' : ''}`}
          onClick={() => setActiveTab('revenue')}
        >
          Gelir Payı & Raporlar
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
        <>
          <section className="card">
            <h2>Yeni Eser Kaydet (Hibrit ISBN)</h2>
            <p className="muted-text" style={{ marginBottom: '1rem' }}>
              ISBN ile künyeyi otomatik çekin, yazar(lar)ı bağlayın ve ilk lisans koşul teklifini oluşturun.
            </p>

              <form onSubmit={handleCreateWork}>
                <div className="form-grid">
                  <div className="form-group">
                    <label htmlFor="pub-isbn">ISBN-10 veya ISBN-13</label>
                    <div className="inline-input-row">
                      <input
                        id="pub-isbn"
                        type="text"
                        required
                        value={isbn}
                        onChange={(e) => setIsbn(e.target.value)}
                        placeholder="9789750738609"
                      />
                      <button
                        type="button"
                        className="btn-soft"
                        disabled={lookingUpIsbn}
                        onClick={handleLookupIsbn}
                      >
                        {lookingUpIsbn ? 'Sorgulanıyor...' : 'ISBN Sorgula'}
                      </button>
                    </div>
                    {isbnLookupInfo?.authors_text && (
                      <div className="muted-text" style={{ marginTop: 4 }}>
                        Katalog yazar bilgisi: {isbnLookupInfo.authors_text}
                      </div>
                    )}
                  </div>

                  <div className="form-group">
                    <label htmlFor="pub-title">Eser Başlığı</label>
                    <input
                      id="pub-title"
                      type="text"
                      required={!isbnLookupInfo?.found}
                      value={title}
                      onChange={(e) => setTitle(e.target.value)}
                      placeholder="Künyeden otomatik gelir veya elle girin"
                    />
                  </div>

                  <div className="form-group">
                    <label htmlFor="pub-year">Basım Yılı</label>
                    <input
                      id="pub-year"
                      type="number"
                      min={1500}
                      max={2100}
                      value={pubYear}
                      onChange={(e) => setPubYear(e.target.value)}
                      placeholder="2025"
                    />
                  </div>

                  <div className="form-group">
                    <label htmlFor="pub-cat">Kategori</label>
                    <input
                      id="pub-cat"
                      type="text"
                      value={category}
                      onChange={(e) => setCategory(e.target.value)}
                      placeholder="Örn: Bilgisayar Mühendisliği"
                    />
                  </div>
                </div>

                <div className="sub-panel" style={{ marginBottom: '1rem' }}>
                  <div className="card-header-row" style={{ marginBottom: '0.6rem' }}>
                    <h3>Yazarlar ve İç Pay Dağılımı (Toplam %100)</h3>
                    <button
                      type="button"
                      className="btn-secondary"
                      onClick={() =>
                        setAuthors((prev) => [
                          ...prev,
                          { mode: 'code', value: '', splitPercent: '0' },
                        ])
                      }
                    >
                      + Yazar Ekle
                    </button>
                  </div>

                  {authors.map((row, idx) => (
                    <div key={idx} style={{ marginBottom: '0.65rem' }}>
                      <div className="author-chip-row">
                        <select
                          aria-label={`Yazar ${idx + 1} arama yöntemi`}
                          value={row.mode}
                          onChange={(e) =>
                            setAuthors((prev) =>
                              prev.map((a, i) =>
                                i === idx
                                  ? {
                                      ...a,
                                      mode: e.target.value as 'code' | 'email',
                                      verifiedName: undefined,
                                    }
                                  : a
                              )
                            )
                          }
                          style={{
                            width: 155,
                            padding: '0.5rem',
                            borderRadius: 8,
                            border: '1px solid var(--border)',
                          }}
                        >
                          <option value="code">Yazar Kodu</option>
                          <option value="email">E-posta / Davet</option>
                        </select>

                        <input
                          type={row.mode === 'email' ? 'email' : 'text'}
                          required
                          aria-label={`Yazar ${idx + 1} bilgisi`}
                          value={row.value}
                          onChange={(e) =>
                            setAuthors((prev) =>
                              prev.map((a, i) =>
                                i === idx
                                  ? {
                                      ...a,
                                      value: e.target.value,
                                      verifiedName: undefined,
                                    }
                                  : a
                              )
                            )
                          }
                          placeholder={
                            row.mode === 'code'
                              ? 'YZR-XXXXXX'
                              : 'yazar@ornek.com'
                          }
                          style={{
                            flex: 2,
                            minWidth: 180,
                            padding: '0.5rem 0.7rem',
                            borderRadius: 8,
                            border: '1px solid var(--border)',
                          }}
                        />

                        <input
                          type="number"
                          required
                          min={1}
                          max={100}
                          aria-label={`Yazar ${idx + 1} pay yüzdesi`}
                          value={row.splitPercent}
                          onChange={(e) =>
                            setAuthors((prev) =>
                              prev.map((a, i) =>
                                i === idx
                                  ? { ...a, splitPercent: e.target.value }
                                  : a
                              )
                            )
                          }
                          style={{
                            width: 90,
                            padding: '0.5rem 0.7rem',
                            borderRadius: 8,
                            border: '1px solid var(--border)',
                          }}
                          title="Yazar içi pay %"
                        />

                        <button
                          type="button"
                          className="btn-soft"
                          onClick={() => handleVerifyAuthor(idx)}
                        >
                          Doğrula
                        </button>

                        {authors.length > 1 && (
                          <button
                            type="button"
                            className="btn-danger"
                            onClick={() =>
                              setAuthors((prev) =>
                                prev.filter((_, i) => i !== idx)
                              )
                            }
                          >
                            Sil
                          </button>
                        )}
                      </div>
                      {row.verifiedName && (
                        <div
                          style={{
                            fontSize: '0.82rem',
                            color: 'var(--sage-text)',
                            marginTop: 2,
                          }}
                        >
                          {row.verifiedName}
                        </div>
                      )}
                    </div>
                  ))}
                </div>

                <div className="form-grid">
                  <div className="form-group">
                    <label htmlFor="pub-perm">İzin Seviyesi</label>
                    <select
                      id="pub-perm"
                      value={permissionLevel}
                      onChange={(e) =>
                        setPermissionLevel(e.target.value as PermissionLevel)
                      }
                    >
                      <option value="academic_only">
                        {PERMISSION_LABELS.academic_only}
                      </option>
                      <option value="commercial_included">
                        {PERMISSION_LABELS.commercial_included}
                      </option>
                      <option value="unavailable">
                        {PERMISSION_LABELS.unavailable}
                      </option>
                    </select>
                  </div>

                  <div className="form-group">
                    <label htmlFor="pub-fee">Lisans Bedeli (TL)</label>
                    <input
                      id="pub-fee"
                      type="number"
                      min={0}
                      step="0.01"
                      required
                      value={feeAmount}
                      onChange={(e) => setFeeAmount(e.target.value)}
                    />
                  </div>

                  <div className="form-group">
                    <label htmlFor="pub-dur">Lisans Süresi (Ay)</label>
                    <input
                      id="pub-dur"
                      type="number"
                      min={1}
                      max={120}
                      required
                      value={durationMonths}
                      onChange={(e) => setDurationMonths(e.target.value)}
                    />
                  </div>

                  <div className="form-group">
                    <label htmlFor="pub-share">
                      Yazar Payı (%) — Yayınevi: %
                      {Math.max(0, 100 - numericAuthorPct)}
                    </label>
                    <input
                      id="pub-share"
                      type="number"
                      min={0}
                      max={100}
                      required
                      value={authorSharePct}
                      onChange={(e) => setAuthorSharePct(e.target.value)}
                    />
                  </div>
                </div>

                <div className="info-box">
                  <strong>Gelir Payı Önizlemesi (%15 Platform Komisyonu):</strong>{' '}
                  Platform {formatMoney(numericFee * 0.15)} · Yazar(lar){' '}
                  {formatMoney((previewNet * numericAuthorPct) / 100)} · Yayınevi{' '}
                  {formatMoney((previewNet * (100 - numericAuthorPct)) / 100)}
                </div>

                <button
                  type="submit"
                  className="btn-primary"
                  disabled={submittingWork}
                >
                  {submittingWork
                    ? 'Kaydediliyor...'
                    : 'Eseri Kaydet ve Yazar Onayına Gönder'}
                </button>
              </form>
          </section>

          <section className="card">
            <h2>Yayınevi Eser Listesi</h2>
            {loading ? (
              <p className="muted-text">Eserler yükleniyor...</p>
            ) : works.length === 0 ? (
              <div className="empty-state">Henüz kayıtlı eseriniz yok.</div>
            ) : (
              <div className="table-wrap">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Eser / ISBN</th>
                      <th>Yazarlar & Davetler</th>
                      <th>Güncel Koşul</th>
                      <th>Durum</th>
                      <th>İşlem</th>
                    </tr>
                  </thead>
                  <tbody>
                    {works.map((w) => {
                      const wMeta = WORK_STATUS_META[w.status];
                      const t = w.current_terms;
                      const tMeta = t ? TERMS_STATUS_META[t.status] : null;
                      return (
                        <tr key={w.id}>
                          <td>
                            <strong>{w.title}</strong>
                            <div className="muted-text">
                              ISBN: {w.isbn}
                              {w.publication_year ? ` · ${w.publication_year}` : ''}
                            </div>
                          </td>
                          <td>
                            {w.authors.map((a) => (
                              <div key={a.author_id}>
                                {a.first_name} {a.last_name}{' '}
                                <span className="muted-text">
                                  ({a.author_code ?? a.email} — %{a.split_percent})
                                </span>
                              </div>
                            ))}
                            {w.pending_invitations.map((inv) => (
                              <div
                                key={inv.id}
                                style={{
                                  fontSize: '0.8rem',
                                  color: 'var(--amber-text)',
                                }}
                              >
                                Davet bekliyor: {inv.email} (%{inv.split_percent})
                              </div>
                            ))}
                          </td>
                          <td>
                            {t ? (
                              <>
                                <div>
                                  <strong>v{t.version_no}:</strong>{' '}
                                  {PERMISSION_LABELS[t.permission_level]}
                                </div>
                                <div className="muted-text">
                                  {formatMoney(t.fee_amount, t.currency)} ·{' '}
                                  {t.duration_months} ay · Yazar %
                                  {t.author_share_pct} / Yayınevi %
                                  {t.publisher_share_pct}
                                </div>
                                {tMeta && (
                                  <span
                                    className={`status-badge ${tMeta.badge}`}
                                    style={{ marginTop: 4 }}
                                  >
                                    {tMeta.label}
                                  </span>
                                )}
                                {t.approvals
                                  .filter((a) => a.decision === 'revision_requested')
                                  .map((a) => (
                                    <div key={a.id} className="sub-panel" style={{ fontSize: '0.85rem' }}>
                                      <div>
                                        <strong>Yazarın revizyon açıklaması:</strong> {a.comment}
                                      </div>
                                      {a.proposed_author_share_pct !== null && (
                                        <div>Önerilen yazar payı: %{a.proposed_author_share_pct}</div>
                                      )}
                                      {a.proposed_fee_amount !== null && (
                                        <div>Önerilen bedel: {formatMoney(a.proposed_fee_amount)}</div>
                                      )}
                                      {a.proposed_publisher_amount !== null && (
                                        <div>
                                          Bu değerlerle %15 komisyondan sonra yayınevine düşecek tutar:{' '}
                                          <strong>{formatMoney(a.proposed_publisher_amount)}</strong>
                                        </div>
                                      )}
                                    </div>
                                  ))}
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
                              <button
                                type="button"
                                className="btn-soft"
                                onClick={() => openTermsModal(w)}
                              >
                                {t?.status === 'revision_requested'
                                  ? 'Revizyona yanıt ver'
                                  : 'Koşulları değiştir'}
                              </button>
                              <button
                                type="button"
                                className="btn-secondary"
                                onClick={() => {
                                  setInviteModalWork(w);
                                  setInviteEmail('');
                                  setInviteSplit('50');
                                }}
                              >
                                Yazar Davet Et
                              </button>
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
        </>
      )}

      {activeTab === 'requests' && (
        <section className="card">
          <h2>Gelen Lisans Talepleri (Çift Onay Akışı)</h2>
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
                    <th>Onaylar</th>
                    <th>Durum</th>
                    <th>İşlem</th>
                  </tr>
                </thead>
                <tbody>
                  {requests.map((req) => {
                    const meta = REQUEST_STATUS_META[req.status];
                    const pubDecided = req.approvals.some(
                      (a) => a.party === 'publisher'
                    );
                    const authorApprovedCount = req.approvals.filter(
                      (a) => a.party === 'author' && a.decision === 'approved'
                    ).length;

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
                                <label htmlFor={`pub-rej-${req.id}`}>
                                  Reddetme Gerekçesi (Zorunlu)
                                </label>
                                <input
                                  id={`pub-rej-${req.id}`}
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
                        <td style={{ fontSize: '0.83rem' }}>
                          <div>Yayınevi: {pubDecided ? 'Karar verildi' : 'Bekliyor'}</div>
                          <div>Yazar onayı: {authorApprovedCount}</div>
                        </td>
                        <td>
                          <span className={`status-badge ${meta.badge}`}>
                            {meta.label}
                          </span>
                        </td>
                        <td>
                          <div className="action-group">
                            {req.status === 'awaiting_approval' && !pubDecided && (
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
                <h2>Yayınevi Lisans ve Gelir Raporu</h2>
                <p className="muted-text">
                  Ödemesi tamamlanan lisanslardan doğan yayınevi gelir payları (%15 platform komisyonu sonrası).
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
              <div className="empty-state">Henüz lisans raporu kaydı yok.</div>
            ) : (
              <div className="table-wrap">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Lisans No</th>
                      <th>Eser</th>
                      <th>Durum</th>
                      <th>Brüt Bedel</th>
                      <th>Yayınevi Payım</th>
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
            <h2>Ödeme Bazlı Gelir Payı Dağılımları</h2>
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

      {termsModalWork && (
        <div className="modal-backdrop" role="dialog" aria-modal="true">
          <div className="modal-card">
            <h2>Koşul Güncelle: {termsModalWork.title}</h2>
            <p className="muted-text" style={{ marginBottom: '1rem' }}>
              Yeni bir koşul sürümü oluşturulur ve yazar onayına gönderilir.
            </p>
            {latestRevision(termsModalWork)?.comment && (
              <div className="info-box">
                <strong>Yazarın açıklaması:</strong> {latestRevision(termsModalWork)?.comment}
              </div>
            )}
            <form onSubmit={handleProposeTerms}>
              <div className="form-group">
                <label htmlFor="edit-perm">İzin Seviyesi</label>
                <select
                  id="edit-perm"
                  value={editPerm}
                  onChange={(e) =>
                    setEditPerm(e.target.value as PermissionLevel)
                  }
                >
                  <option value="academic_only">
                    {PERMISSION_LABELS.academic_only}
                  </option>
                  <option value="commercial_included">
                    {PERMISSION_LABELS.commercial_included}
                  </option>
                  <option value="unavailable">
                    {PERMISSION_LABELS.unavailable}
                  </option>
                </select>
              </div>
              <div className="form-grid">
                <div className="form-group">
                  <label htmlFor="edit-fee">Lisans Bedeli (TL)</label>
                  <input
                    id="edit-fee"
                    type="number"
                    min={0}
                    step="0.01"
                    required
                    value={editFee}
                    onChange={(e) => setEditFee(e.target.value)}
                  />
                </div>
                <div className="form-group">
                  <label htmlFor="edit-dur">Süre (Ay)</label>
                  <input
                    id="edit-dur"
                    type="number"
                    min={1}
                    max={120}
                    required
                    value={editDuration}
                    onChange={(e) => setEditDuration(e.target.value)}
                  />
                </div>
              </div>
              <div className="form-group">
                <label htmlFor="edit-share">
                  Yazar Payı (%) — Yayınevi: %
                  {Math.max(0, 100 - Number(editAuthorShare || 0))}
                </label>
                <input
                  id="edit-share"
                  type="number"
                  min={0}
                  max={100}
                  required
                  value={editAuthorShare}
                  onChange={(e) => setEditAuthorShare(e.target.value)}
                />
              </div>
              <div className="form-group">
                <label htmlFor="edit-note">Revizyon Notu (İsteğe bağlı)</label>
                <textarea
                  id="edit-note"
                  rows={2}
                  value={editNote}
                  onChange={(e) => setEditNote(e.target.value)}
                  placeholder="Yazarın talebine istinaden oran güncellendi..."
                />
              </div>
              <div className="action-group">
                <button type="submit" className="btn-primary">
                  Yeni Sürümü Gönder
                </button>
                <button
                  type="button"
                  className="btn-secondary"
                  onClick={() => setTermsModalWork(null)}
                >
                  İptal
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {inviteModalWork && (
        <div className="modal-backdrop" role="dialog" aria-modal="true">
          <div className="modal-card">
            <h2>Yazar Davet Et: {inviteModalWork.title}</h2>
            <p className="muted-text" style={{ marginBottom: '1rem' }}>
              Platformda kayıtlı olmayan yazara e-posta ile davet bağlantısı gönderilir.
            </p>
            <form onSubmit={handleInviteAuthor}>
              <div className="form-group">
                <label htmlFor="inv-email">Yazar E-posta Adresi</label>
                <input
                  id="inv-email"
                  type="email"
                  required
                  value={inviteEmail}
                  onChange={(e) => setInviteEmail(e.target.value)}
                  placeholder="yazar@universite.edu.tr"
                />
              </div>
              <div className="form-group">
                <label htmlFor="inv-split">Yazar İçi Pay Oranı (%)</label>
                <input
                  id="inv-split"
                  type="number"
                  min={1}
                  max={100}
                  required
                  value={inviteSplit}
                  onChange={(e) => setInviteSplit(e.target.value)}
                />
              </div>
              <div className="action-group">
                <button type="submit" className="btn-primary">
                  Davet Gönder
                </button>
                <button
                  type="button"
                  className="btn-secondary"
                  onClick={() => setInviteModalWork(null)}
                >
                  İptal
                </button>
              </div>
            </form>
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