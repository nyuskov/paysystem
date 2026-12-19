export interface AuthUser {
  id: string
  email: string
  company_name?: string | null
  is_active?: boolean
  is_verified?: boolean
  balance?: number
  avatar?: string
}

export interface MerchantStore {
  id: string
  name: string
  website_url: string
  created_at: string
}

export interface ApiKey {
  id: string
  name: string
  key_prefix: string
  livemode: boolean
  created_at: string
  last_used_at: string | null
  revoked_at: string | null
}

export interface ApiKeyCreated extends ApiKey {
  api_key: string
}

export interface WebhookEndpoint {
  id: string
  url: string
  secret: string
  enabled: boolean
  created_at: string
}

export type PaymentStatus
  = | "created"
    | "requires_action"
    | "authorized"
    | "succeeded"
    | "failed"
    | "canceled"
    | "partially_refunded"
    | "refunded";

export interface Payment {
  id: string
  store_id: string
  amount_minor: number
  currency: string
  status: PaymentStatus
  order_id: string
  description: string | null
  return_url: string | null
  provider: string
  payment_method: string | null
  customer_email: string | null
  fee_amount_minor: number
  net_amount_minor: number
  created_at: string
  paid_at: string | null
  authorized_at: string | null
  canceled_at: string | null
  checkout_url?: string | null
}

export interface PaymentEvent {
  id: string
  event_type: string
  from_status: PaymentStatus | null
  to_status: PaymentStatus | null
  created_at: string
}

export interface Refund {
  id: string
  payment_id: string
  amount_minor: number
  status: "pending" | "succeeded" | "failed"
  provider_refund_id: string | null
  reason: string | null
  created_at: string
  updated_at: string
}

export interface PaymentDetail extends Payment {
  events: PaymentEvent[]
  refunds: Refund[]
}

export interface Checkout {
  payment_id: string
  status: PaymentStatus
  amount_minor: number
  currency: string
  order_id: string
  description: string | null
  store_name: string
  return_url: string | null
  checkout_url: string | null
  can_simulate: boolean
}

export interface Balance {
  store_id: string
  balances: Record<string, number>
}
