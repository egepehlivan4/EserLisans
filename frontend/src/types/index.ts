// --- ENUM'LAR ---
export type UserRole = 'publisher_staff' | 'author' | 'licensee' | 'admin';
export type OrganizationType = 'publisher' | 'licensee';
export type WorkMetadataSource =
  | 'local_catalog'
  | 'google_books'
  | 'open_library'
  | 'manual';
export type WorkStatus = 'pending_approval' | 'licensable' | 'unavailable';
export type PermissionLevel =
  | 'academic_only'
  | 'commercial_included'
  | 'unavailable';
export type TermsStatus =
  | 'proposed'
  | 'revision_requested'
  | 'approved'
  | 'superseded';
export type ApprovalDecision = 'approved' | 'revision_requested';
export type IntendedUse = 'academic_noncommercial' | 'commercial';
export type RequestStatus =
  | 'requested'
  | 'awaiting_approval'
  | 'approved'
  | 'awaiting_payment'
  | 'active'
  | 'expired'
  | 'rejected';
export type ApprovalParty = 'author' | 'publisher';
export type RequestDecision = 'approved' | 'rejected';
export type PaymentStatus = 'pending' | 'succeeded' | 'failed';
export type PaymentProvider = 'internal_simulation' | 'iyzico_sandbox';
export type PaymentFailureReason =
  | 'insufficient_funds'
  | 'invalid_card'
  | 'suspected_fraud'
  | 'provider_error';
export type RecipientType = 'author' | 'publisher' | 'platform';
export type InvitationStatus = 'pending' | 'accepted' | 'expired' | 'cancelled';
export type AiUsageType = 'pretraining' | 'fine_tuning' | 'evaluation' | 'other';
export type SimulationScenario =
  | 'success'
  | 'insufficient_funds'
  | 'invalid_card'
  | 'suspected_fraud'
  | 'provider_error';

export type DecimalValue = string | number;

// --- AUTH & ADMIN ---
export interface OrganizationCreate {
  name: string;
  tax_or_mersis_no: string;
  corporate_email: string;
}

export interface Organization {
  id: number;
  type: OrganizationType;
  name: string;
  tax_or_mersis_no: string;
  corporate_email: string;
  created_at: string;
}

export interface User {
  id: number;
  email: string;
  first_name: string;
  last_name: string;
  role: UserRole;
  author_code: string | null;
  organization_id: number | null;
  organization: Organization | null;
  is_active: boolean;
  privacy_notice_accepted_at: string;
  pilot_consent_at: string | null;
  created_at: string;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
  expires_in: number;
  user: User;
}

interface RegisterBasePayload {
  email: string;
  password: string;
  first_name: string;
  last_name: string;
  privacy_notice_accepted: boolean;
  pilot_consent_accepted: boolean;
}

export interface PublisherRegisterPayload extends RegisterBasePayload {
  role: 'publisher_staff';
  organization: OrganizationCreate;
}

export interface AuthorRegisterPayload extends RegisterBasePayload {
  role: 'author';
  invitation_token?: string;
}

export interface LicenseeRegisterPayload extends RegisterBasePayload {
  role: 'licensee';
}

export type RegisterPayload =
  | PublisherRegisterPayload
  | AuthorRegisterPayload
  | LicenseeRegisterPayload;

// --- ESER YÖNETİMİ (WORKS) ---
export interface IsbnLookupResponse {
  isbn: string;
  found: boolean;
  metadata_source: WorkMetadataSource | null;
  title: string | null;
  authors_text: string | null;
  publisher_name: string | null;
  publication_year: number | null;
  language_code: string;
  category: string | null;
}

export interface AuthorLookupResponse {
  id: number;
  author_code: string;
  first_name: string;
  last_name: string;
  email: string;
}

export interface WorkAuthor {
  author_id: number;
  author_code: string | null;
  first_name: string;
  last_name: string;
  email: string | null;
  split_percent: DecimalValue | null;
}

export interface Invitation {
  id: number;
  email: string;
  work_id: number;
  split_percent: DecimalValue;
  status: InvitationStatus;
  expires_at: string;
  created_at: string;
}

export interface TermsApproval {
  id: number;
  terms_id: number;
  author_id: number;
  decision: ApprovalDecision;
  comment: string | null;
  proposed_author_share_pct: number | null;
  proposed_fee_amount: DecimalValue | null;
  proposed_publisher_amount: DecimalValue | null;
  decided_at: string;
}

export interface LicenseTerms {
  id: number;
  work_id: number;
  version_no: number;
  permission_level: PermissionLevel;
  fee_amount: DecimalValue;
  currency: string;
  duration_months: number;
  author_share_pct: DecimalValue | null;
  publisher_share_pct: DecimalValue | null;
  status: TermsStatus;
  proposed_by_user_id: number;
  revision_note: string | null;
  created_at: string;
  approvals: TermsApproval[];
}

export interface Work {
  id: number;
  isbn: string;
  title: string;
  publisher_org_id: number;
  publisher_name: string | null;
  publication_year: number | null;
  language_code: string;
  category: string | null;
  metadata_source: WorkMetadataSource;
  status: WorkStatus;
  registered_by_user_id: number;
  created_at: string;
  updated_at: string;
  authors: WorkAuthor[];
  pending_invitations: Invitation[];
  current_terms: LicenseTerms | null;
  terms_versions: LicenseTerms[];
}

// --- LİSANSLAMA & ÖDEME ---
export interface RequestApproval {
  id: number;
  request_id: number;
  party: ApprovalParty;
  user_id: number;
  decision: RequestDecision;
  comment: string | null;
  decided_at: string;
}

export interface License {
  id: number;
  request_id: number;
  license_number: string;
  contract_template_version: string;
  is_sample_contract: boolean;
  starts_on: string;
  ends_on: string;
  created_at: string;
}

export interface RevenueShare {
  id: number;
  payment_id: number;
  recipient_type: RecipientType;
  recipient_user_id: number | null;
  recipient_org_id: number | null;
  share_percent: DecimalValue;
  amount: DecimalValue;
  created_at: string;
  work_id: number | null;
  work_title: string | null;
  fee_amount: DecimalValue | null;
}

export interface Payment {
  id: number;
  request_id: number;
  amount: DecimalValue;
  currency: string;
  status: PaymentStatus;
  provider: PaymentProvider;
  provider_reference: string | null;
  failure_reason: PaymentFailureReason | null;
  idempotency_key: string;
  completed_at: string | null;
  review_flagged_at?: string | null; // iyzico: ödeme incelemede
  page_resumable?: boolean; // iyzico: aynı ödeme sayfasına dönülebilir
  created_at: string;
  revenue_shares: RevenueShare[];
}

export interface PaymentAttemptResponse {
  payment: Payment;
  request_status: RequestStatus;
  license: License | null;
  idempotent_replay: boolean;
  error_message: string | null;
}

// iyzico sandbox Checkout Form: kart bilgisi iyzico'nun sayfasına girilir (FR-4.7.5)
export interface IyzicoInitializeResponse extends PaymentAttemptResponse {
  payment_page_url: string | null;
}

export type PaymentProviderSetting = 'simulasyon' | 'iyzico';

export interface PaymentConfig {
  saglayici: PaymentProviderSetting;
}

export interface LicenseRequest {
  id: number;
  work_id: number;
  work_title: string | null;
  work_isbn: string | null;
  terms_id: number;
  fee_amount: DecimalValue | null;
  currency: string;
  duration_months: number | null;
  permission_level: PermissionLevel | null;
  usage_report_count: number;
  licensee_user_id: number;
  licensee_org_id: number | null;
  intended_use: IntendedUse;
  purpose_description: string;
  status: RequestStatus;
  rejection_reason: string | null;
  created_at: string;
  updated_at: string;
  approvals: RequestApproval[];
  license: License | null;
  payments: Payment[];
}

export interface RevenueSummaryResponse {
  total_amount: DecimalValue;
  count: number;
  items: RevenueShare[];
}

export interface InvitationInfo {
  email: string;
  work_title: string;
  publisher_name: string;
}

export interface AccountListItem {
  id: number;
  first_name: string;
  last_name: string;
  email: string;
  role: UserRole;
  organization_name: string | null;
  tax_or_mersis_no: string | null;
  is_active: boolean;
}

// --- RAPORLAMA & DENETİM ---
export interface UsageReport {
  id: number;
  license_id: number;
  reported_by_user_id: number;
  usage_type: AiUsageType;
  period_start: string;
  period_end: string;
  model_name: string | null;
  description: string;
  declaration_accepted: boolean;
  reported_at: string;
}

export interface AuditLog {
  id: number;
  occurred_at: string;
  actor_user_id: number | null;
  action: string;
  entity_type: string;
  entity_id: string | null;
  old_value: Record<string, unknown> | null;
  new_value: Record<string, unknown> | null;
  ip_address: string | null;
}

export interface LicenseReportRow {
  request_id: number;
  license_number: string | null;
  work_isbn: string;
  work_title: string;
  status: RequestStatus;
  intended_use: IntendedUse;
  fee_amount: DecimalValue;
  currency: string;
  starts_on: string | null;
  ends_on: string | null;
  my_revenue_share: DecimalValue;
  platform_commission: DecimalValue;
  usage_report_count: number;
  created_at: string;
}