import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { CreditCard, ExternalLink } from 'lucide-react'
import { useEffect } from 'react'
import { useSearchParams } from 'react-router-dom'
import {
  applyCheckout,
  type Billing,
  getBilling,
  openPortal,
  startCheckout,
} from '../../api/billing'
import { ME_KEY } from '../../auth/useMe'
import { PageHeader, QueryState } from '../../components/ui'
import { fmtDate } from '../../lib/dates'
import { toast } from '../../lib/toast'

const STATUS_TEXT: Record<Billing['billing_status'], string> = {
  manual: 'Set up by CARGONEX',
  pending: 'Waiting for your first payment',
  active: 'Active, renews monthly',
  past_due: 'Last payment failed: update your card',
  canceled: 'Canceled: runs until the paid date',
}

/** The client admin's subscription: AED 350/month through Stripe. */
export function BillingPage() {
  const queryClient = useQueryClient()
  const [params, setParams] = useSearchParams()
  const sessionId = params.get('session_id')
  const billing = useQuery({ queryKey: ['billing'], queryFn: getBilling })

  // Back from Stripe Checkout: apply the payment now rather than wait for the webhook.
  const applied = useMutation({
    mutationFn: applyCheckout,
    onSuccess: (b) => {
      queryClient.setQueryData(['billing'], b)
      queryClient.invalidateQueries({ queryKey: ME_KEY })
      if (b.access === 'ok') toast('Payment received. Thank you!')
      setParams({}, { replace: true })
    },
    onError: (e) => toast(e.message, 'error'),
  })
  const { mutate: apply } = applied
  useEffect(() => {
    if (sessionId) apply(sessionId)
  }, [sessionId, apply])

  const go = (fn: () => Promise<{ url: string }>) => async () => {
    try {
      window.location.assign((await fn()).url)
    } catch (e) {
      toast((e as Error).message, 'error')
    }
  }

  return (
    <div className="max-w-2xl">
      <PageHeader
        title="Billing"
        subtitle="Your CARGONEX subscription. Payments are handled securely by Stripe."
      />
      <QueryState query={billing}>
        {(b) => (
          <div className="space-y-4">
            {b.access === 'unpaid' && (
              <p className="alert-error">
                Your subscription is not paid, so your team cannot use CARGONEX.
                Pay below to switch everything back on.
              </p>
            )}
            <div className="grid gap-3 rounded-lg border border-slate-200 p-4 text-sm sm:grid-cols-2">
              <Item label="Plan" value={`Standard · ${b.price_label}`} />
              <Item label="Status" value={STATUS_TEXT[b.billing_status]} />
              <Item
                label="Paid until"
                value={b.paid_through ? fmtDate(b.paid_through) : '—'}
              />
              <Item
                label="Access"
                value={b.access === 'ok' ? 'Open' : 'Locked until paid'}
              />
            </div>
            {!b.online_payment ? (
              <p className="text-sm text-slate-600">
                Online payment is not switched on yet. Contact CARGONEX to
                renew.
              </p>
            ) : (
              <div className="flex flex-wrap gap-2">
                {/* past_due: fix the card in the portal, not a second subscription */}
                {!(
                  b.can_manage &&
                  ['active', 'past_due'].includes(b.billing_status)
                ) && (
                  <button
                    className="btn btn-primary"
                    disabled={applied.isPending}
                    onClick={go(startCheckout)}
                  >
                    <CreditCard size={15} /> Pay {b.price_label}
                  </button>
                )}
                {b.can_manage && (
                  <button className="btn" onClick={go(openPortal)}>
                    <ExternalLink size={15} /> Manage card, invoices or cancel
                  </button>
                )}
              </div>
            )}
          </div>
        )}
      </QueryState>
    </div>
  )
}

function Item({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <p className="text-xs text-slate-500 uppercase">{label}</p>
      <p className="font-medium text-slate-900">{value}</p>
    </div>
  )
}
