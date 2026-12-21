import type {
  AiUsageType,
  DecimalValue,
  IntendedUse,
  PaymentFailureReason,
  PermissionLevel,
  RequestStatus,
  TermsStatus,
  UserRole,
  WorkMetadataSource,
  WorkStatus,
} from '../types';

export function formatMoney(
  value: DecimalValue | null | undefined,
  currency = 'TRY'
): string {
  const num = Number(value ?? 0);
  const formatted = num.toLocaleString('tr-TR', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
  return `${formatted} ${currency === 'TRY' ? 'TL' : currency}`;
}

export function formatDate(value: string | null | undefined): string {
  if (!value) return '—';
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return value;
  return d.toLocaleDateString('tr-TR', {
    day: '2-digit',
    month: '2-digit',
    year: 'numeric',
  });
}

export function formatDateTime(value: string | null | undefined): string {
  if (!value) return '—';
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return value;
  return d.toLocaleString('tr-TR', {
    day: '2-digit',
    month: '2-digit',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });
}

export const PERMISSION_LABELS: Record<PermissionLevel, string> = {
  academic_only: 'Yalnızca Akademik / Ticari Olmayan',
  commercial_included: 'Ticari Kullanım Dahil',
  unavailable: 'YZ Eğitimine Kapalı (Kullanılamaz)',
};

export const WORK_STATUS_META: Record<
  WorkStatus,
  { label: string; badge: string }
> = {
  pending_approval: { label: 'Yazar Onayı Bekliyor', badge: 'badge-amber' },
  licensable: { label: 'Lisanslanabilir', badge: 'badge-sage' },
  unavailable: { label: 'Kullanılamaz', badge: 'badge-slate' },
};

export const TERMS_STATUS_META: Record<
  TermsStatus,
  { label: string; badge: string }
> = {
  proposed: { label: 'Teklif Edildi', badge: 'badge-indigo' },
  revision_requested: { label: 'Revizyon İstendi', badge: 'badge-rose' },
  approved: { label: 'Onaylandı', badge: 'badge-sage' },
  superseded: { label: 'Eski Sürüm', badge: 'badge-slate' },
};

export const REQUEST_STATUS_META: Record<
  RequestStatus,
  { label: string; badge: string }
> = {
  requested: { label: 'Talep Edildi', badge: 'badge-indigo' },
  awaiting_approval: { label: 'Hak Sahipleri Onayı Bekleniyor', badge: 'badge-amber' },
  approved: { label: 'Onaylandı', badge: 'badge-indigo' },
  awaiting_payment: { label: 'Ödeme Bekleniyor', badge: 'badge-amber' },
  active: { label: 'Aktif', badge: 'badge-sage' },
  expired: { label: 'Süresi Doldu', badge: 'badge-slate' },
  rejected: { label: 'Reddedildi', badge: 'badge-rose' },
};

export const ROLE_LABELS: Record<UserRole, string> = {
  publisher_staff: 'Yayınevi Yetkilisi',
  author: 'Yazar',
  licensee: 'Lisans Alıcısı',
  admin: 'Sistem Yöneticisi',
};

export const INTENDED_USE_LABELS: Record<IntendedUse, string> = {
  academic_noncommercial: 'Akademik / Ticari Olmayan',
  commercial: 'Ticari YZ Eğitimi',
};

export const AI_USAGE_LABELS: Record<AiUsageType, string> = {
  pretraining: 'Ön Eğitim (Pre-training)',
  fine_tuning: 'İnce Ayar (Fine-tuning)',
  evaluation: 'Değerlendirme / Benchmark',
  other: 'Diğer',
};

// FR-4.7.10: "Ödeme alınamadı" mesajında sağlayıcının gerekçesi
export const PAYMENT_FAILURE_LABELS: Record<PaymentFailureReason, string> = {
  insufficient_funds: 'Yetersiz bakiye.',
  invalid_card: 'Kart bilgisi hatalı ya da kart kullanılamıyor.',
  suspected_fraud: 'Şüpheli işlem uyarısı.',
  provider_error: 'Ödeme sağlayıcısına ulaşılamadı ya da sonuç doğrulanamadı, lütfen tekrar deneyin.',
};

export const METADATA_SOURCE_LABELS: Record<WorkMetadataSource, string> = {
  local_catalog: 'Yerel Katalog',
  google_books: 'Google Books',
  open_library: 'Open Library',
  manual: 'Elle Giriş',
};