// What each master list shows and edits. The page and drawer are generic; this is the data.
import type { ReactNode } from 'react'
import type { ListName, ListRow } from '../../api/lists'
import { fmtDate } from '../../lib/dates'
import {
  money,
  PAY_TYPE_LABEL,
  payRateLabel,
  type PayType,
} from '../../lib/money'

export type FieldKind =
  | 'text'
  | 'email'
  | 'tel'
  | 'int'
  | 'date'
  | 'money'
  | 'bool'
  | 'textarea'
  | 'select'
  | 'payrate'
  | 'dispatcher'

export type FieldDef = {
  key: string
  label: string
  kind?: FieldKind
  options?: [string, string][]
  required?: boolean
  wide?: boolean // spans both columns
  hint?: string
}

export type Column<T> = {
  label: string
  render: (row: T) => ReactNode
  className?: string
}

export type ListDef<L extends ListName> = {
  title: string
  singular: string
  columns: Column<ListRow[L]>[]
  fields: FieldDef[]
  defaults: Record<string, unknown>
  expiryKeys?: (keyof ListRow[L] & string)[]
}

const ADDRESS: FieldDef[] = [
  { key: 'address1', label: 'Address', wide: true },
  { key: 'address2', label: 'Address line 2', wide: true },
  { key: 'city', label: 'City' },
  { key: 'state', label: 'Emirate / state' },
  { key: 'postal_code', label: 'P.O. box / postal code' },
  { key: 'country', label: 'Country' },
]

const place = (r: { city: string | null; state: string | null }) =>
  [r.city, r.state].filter(Boolean).join(', ') || '—'

export const LISTS: { [L in ListName]: ListDef<L> } = {
  customers: {
    title: 'Customers',
    singular: 'customer',
    columns: [
      { label: 'Name', render: (r) => r.name, className: 'font-medium' },
      { label: 'Dispatcher', render: (r) => r.dispatcher_name ?? '—' },
      { label: 'City', render: place },
      { label: 'Contact', render: (r) => r.contact_name ?? '—' },
      { label: 'Phone', render: (r) => r.phone ?? '—' },
      { label: 'Terms', render: (r) => `${r.payment_terms_days} days` },
      { label: 'Credit limit', render: (r) => money(r.credit_limit_cents) },
    ],
    fields: [
      { key: 'name', label: 'Name', required: true, wide: true },
      {
        key: 'dispatcher_id',
        label: 'Dispatcher',
        kind: 'dispatcher',
        wide: true,
        hint: 'Only this dispatcher can book loads for this customer.',
      },
      ...ADDRESS,
      { key: 'contact_name', label: 'Contact name' },
      { key: 'phone', label: 'Phone', kind: 'tel' },
      { key: 'email', label: 'Billing email', kind: 'email', wide: true },
      { key: 'payment_terms_days', label: 'Payment terms (days)', kind: 'int' },
      { key: 'credit_limit_cents', label: 'Credit limit', kind: 'money' },
      { key: 'notes', label: 'Notes', kind: 'textarea', wide: true },
    ],
    defaults: { country: 'AE', payment_terms_days: 30, is_active: true },
  },
  locations: {
    title: 'Locations',
    singular: 'location',
    columns: [
      { label: 'Name', render: (r) => r.name, className: 'font-medium' },
      { label: 'Address', render: (r) => r.address1 ?? '—' },
      { label: 'City', render: place },
      { label: 'Hours', render: (r) => r.hours ?? '—' },
      {
        label: 'Appt.',
        render: (r) => (r.appointment_required ? 'Required' : '—'),
      },
    ],
    fields: [
      { key: 'name', label: 'Name', required: true, wide: true },
      ...ADDRESS,
      { key: 'contact_name', label: 'Contact name' },
      { key: 'phone', label: 'Phone', kind: 'tel' },
      { key: 'hours', label: 'Hours', hint: 'e.g. Mon–Fri 7am–3pm' },
      {
        key: 'appointment_required',
        label: 'Appointment required',
        kind: 'bool',
      },
      {
        key: 'notes',
        label: 'Notes for drivers and carriers',
        kind: 'textarea',
        wide: true,
        hint: 'Printed on the rate confirmation, e.g. “Door 3, ask for Bob”.',
      },
    ],
    defaults: { country: 'AE', appointment_required: false, is_active: true },
  },
  drivers: {
    title: 'Drivers',
    singular: 'driver',
    columns: [
      { label: 'Name', render: (r) => r.name, className: 'font-medium' },
      { label: 'Phone', render: (r) => r.phone ?? '—' },
      {
        label: 'Default pay',
        render: (r) =>
          `${PAY_TYPE_LABEL[r.default_pay_type]} · ${payRateLabel(r.default_pay_type, r.default_pay_rate)}`,
      },
      { label: 'CDL expiry', render: (r) => fmtDate(r.cdl_expiry) },
      { label: 'Medical card', render: (r) => fmtDate(r.medical_card_expiry) },
    ],
    fields: [
      { key: 'first_name', label: 'First name', required: true },
      { key: 'last_name', label: 'Last name', required: true },
      { key: 'phone', label: 'Phone', kind: 'tel' },
      { key: 'email', label: 'Email', kind: 'email' },
      {
        key: 'default_pay_type',
        label: 'Default pay type',
        kind: 'select',
        options: Object.entries(PAY_TYPE_LABEL) as [PayType, string][],
      },
      { key: 'default_pay_rate', label: 'Default pay rate', kind: 'payrate' },
      { key: 'cdl_number', label: 'CDL number' },
      { key: 'cdl_expiry', label: 'CDL expiry', kind: 'date' },
      {
        key: 'medical_card_expiry',
        label: 'Medical card expiry',
        kind: 'date',
      },
      { key: 'drug_test_date', label: 'Last drug test', kind: 'date' },
    ],
    defaults: {
      default_pay_type: 'per_mile',
      default_pay_rate: 0,
      is_active: true,
    },
    expiryKeys: ['cdl_expiry', 'medical_card_expiry'],
  },
  trucks: {
    title: 'Trucks',
    singular: 'truck',
    columns: [
      { label: 'Unit', render: (r) => r.unit_number, className: 'font-medium' },
      {
        label: 'Truck',
        render: (r) =>
          [r.year, r.make, r.model].filter(Boolean).join(' ') || '—',
      },
      {
        label: 'Plate',
        render: (r) =>
          [r.plate, r.plate_state].filter(Boolean).join(' · ') || '—',
      },
      { label: 'Plate exp.', render: (r) => fmtDate(r.plate_expiry) },
      { label: 'Inspection', render: (r) => fmtDate(r.inspection_expiry) },
      { label: 'Insurance', render: (r) => fmtDate(r.insurance_expiry) },
    ],
    fields: [
      { key: 'unit_number', label: 'Unit number', required: true },
      { key: 'year', label: 'Year', kind: 'int' },
      { key: 'make', label: 'Make' },
      { key: 'model', label: 'Model' },
      { key: 'vin', label: 'VIN', wide: true },
      { key: 'plate', label: 'Plate' },
      { key: 'plate_state', label: 'Plate state' },
      { key: 'plate_expiry', label: 'Plate expiry', kind: 'date' },
      { key: 'inspection_expiry', label: 'Inspection expiry', kind: 'date' },
      { key: 'insurance_expiry', label: 'Insurance expiry', kind: 'date' },
    ],
    defaults: { is_active: true },
    expiryKeys: ['plate_expiry', 'inspection_expiry', 'insurance_expiry'],
  },
  trailers: {
    title: 'Trailers',
    singular: 'trailer',
    columns: [
      { label: 'Unit', render: (r) => r.unit_number, className: 'font-medium' },
      { label: 'Type', render: (r) => r.trailer_type ?? '—' },
      { label: 'Plate', render: (r) => r.plate ?? '—' },
      { label: 'Plate exp.', render: (r) => fmtDate(r.plate_expiry) },
      { label: 'Inspection', render: (r) => fmtDate(r.inspection_expiry) },
    ],
    fields: [
      { key: 'unit_number', label: 'Unit number', required: true },
      {
        key: 'trailer_type',
        label: 'Type',
        hint: 'e.g. 53′ Dry Van, Reefer, Flatbed',
      },
      { key: 'plate', label: 'Plate' },
      { key: 'plate_expiry', label: 'Plate expiry', kind: 'date' },
      { key: 'inspection_expiry', label: 'Inspection expiry', kind: 'date' },
    ],
    defaults: { is_active: true },
    expiryKeys: ['plate_expiry', 'inspection_expiry'],
  },
  carriers: {
    title: 'Carriers',
    singular: 'carrier',
    columns: [
      { label: 'Name', render: (r) => r.name, className: 'font-medium' },
      {
        label: 'MC / DOT',
        render: (r) =>
          [r.mc_number, r.dot_number].filter(Boolean).join(' / ') || '—',
      },
      { label: 'City', render: place },
      { label: 'Contact', render: (r) => r.contact_name ?? '—' },
      { label: 'Phone', render: (r) => r.phone ?? '—' },
      { label: 'Insurance exp.', render: (r) => fmtDate(r.insurance_expiry) },
    ],
    fields: [
      { key: 'name', label: 'Name', required: true, wide: true },
      { key: 'mc_number', label: 'MC number' },
      { key: 'dot_number', label: 'DOT number' },
      ...ADDRESS,
      { key: 'contact_name', label: 'Contact name' },
      { key: 'phone', label: 'Phone', kind: 'tel' },
      { key: 'email', label: 'Dispatch email', kind: 'email', wide: true },
      { key: 'tax_id', label: 'Tax ID' },
      { key: 'payment_terms_days', label: 'Payment terms (days)', kind: 'int' },
      { key: 'insurance_provider', label: 'Insurance provider' },
      { key: 'insurance_expiry', label: 'Insurance expiry', kind: 'date' },
    ],
    defaults: { country: 'AE', payment_terms_days: 30, is_active: true },
    expiryKeys: ['insurance_expiry'],
  },
}

export const isListName = (s: string | undefined): s is ListName =>
  !!s && s in LISTS
