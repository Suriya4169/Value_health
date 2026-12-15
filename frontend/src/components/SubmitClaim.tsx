
import { useState } from 'react'
import type { FormEvent, ChangeEvent } from 'react'
import axios from 'axios'
import {
  FileText,
  Sparkles,
  CircleCheck,
  CircleX,
  AlertCircle,
  Loader2,
  UploadCloud,
  FileCheck,
} from 'lucide-react'

interface ClaimResult {
  claim_id: number
  decision: string
  rule_id: string
  reason: string
  extracted_bill: Record<string, unknown>
  retrieved_rules: string[]
}

const initialForm = {
  employee_id: '',
  grade: 'G2',
  trip_purpose: '',
  trip_start: '',
  trip_end: '',
  submitted_on: '',
  prior_approval_ref: '',
  manager_note: '',
}

const fields = [
  { key: 'employee_id', label: 'Employee ID', type: 'text' },
  { key: 'grade', label: 'Employee Grade', type: 'text' },
  { key: 'trip_purpose', label: 'Trip Purpose', type: 'text' },
  { key: 'trip_start', label: 'Trip Start Date', type: 'date' },
  { key: 'trip_end', label: 'Trip End Date', type: 'date' },
  { key: 'submitted_on', label: 'Submission Date', type: 'date' },
] as const

const inputStyle =
  'w-full border border-slate-300 rounded-lg px-4 py-3 mt-2 outline-none focus:ring-2 focus:ring-blue-500 bg-white'

function SubmitClaim() {
  const [form, setForm] = useState(initialForm)
  const [billText, setBillText] = useState('')
  const [result, setResult] = useState<ClaimResult | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [uploading, setUploading] = useState(false)
  const [uploadedFile, setUploadedFile] = useState('')
  const [uploadError, setUploadError] = useState('')

  const updateField = (key: keyof typeof initialForm, value: string) => {
    setForm(previous => ({
      ...previous,
      [key]: value,
    }))
  }

const handlePdfUpload = async (
  event: ChangeEvent<HTMLInputElement>
) => {
  const file = event.target.files?.[0]

  event.target.value = ''

  if (!file || uploading || loading) return

  setUploadError('')
  setUploadedFile('')

  if (!file.name.toLowerCase().endsWith('.pdf')) {
    setUploadError('Please select a valid PDF file.')
    return
  }

  if (file.size > 10 * 1024 * 1024) {
    setUploadError('PDF file must not exceed 10 MB.')
    return
  }

  setUploading(true)
  setBillText('')
  setResult(null)

  try {
    const formData = new FormData()
    formData.append('file', file)

    const response = await axios.post<{
      filename: string
      text: string
    }>('/api/extract-pdf', formData)

    setBillText(response.data.text)
    setUploadedFile(response.data.filename)
  } catch (err: unknown) {
    if (axios.isAxiosError(err)) {
      const detail = err.response?.data?.detail

      setUploadError(
        typeof detail === 'string'
          ? detail
          : 'Unable to extract PDF text. Please try again.'
      )
    } else {
      setUploadError('An unexpected upload error occurred.')
    }
  } finally {
    setUploading(false)
  }
}


  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (loading || uploading) return

    setLoading(true)
    setError('')
    setResult(null)

    try {
      const response = await axios.post<ClaimResult>('/api/claims', {
        form: {
            ...form,
            employee_id: form.employee_id.trim(),
          },
        bill_text: billText,
        split: 'prod',
      })

      setResult(response.data)
    } catch (err: unknown) {
      if (axios.isAxiosError(err)) {
        const detail = err.response?.data?.detail

        setError(
          typeof detail === 'string'
            ? detail
            : Array.isArray(detail)
              ? detail.map(item => item.msg).join('; ')
              : 'Unable to submit claim. Check the backend before retrying.'
        )
      } else {
        setError('An unexpected error occurred.')
      }
    } finally {
      setLoading(false)
    }
  }

  const approved = result?.decision === 'approve'
  const rejected = result?.decision === 'reject'

  const decisionStyle = approved
    ? 'bg-green-50 text-green-700 border-green-200'
    : rejected
      ? 'bg-red-50 text-red-700 border-red-200'
      : 'bg-amber-50 text-amber-700 border-amber-200'

  return (
    <div>
      <div className="mb-6">
        <h2 className="text-2xl font-bold">Submit Expense Claim</h2>
        <p className="text-slate-500 mt-1">
          Enter your trip details and receipt information for automated verification.
        </p>
      </div>

      <div className="grid grid-cols-1 xl:grid-cols-5 gap-6 items-start">

        {/* Submission form */}
        <form
          onSubmit={handleSubmit}
          className="xl:col-span-3 bg-white border border-slate-200 rounded-2xl p-6 shadow-sm"
        >
          <div className="flex items-center gap-3 mb-6">
            <FileText className="text-blue-600" />
            <h3 className="text-lg font-bold">Employee & Trip Details</h3>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
            {fields.map(field => (
              <label key={field.key} className="text-sm font-medium">
                {field.label}
                <input
                  type={field.type}
                  value={form[field.key]}
                  onChange={event =>
                    updateField(field.key, event.target.value)
                  }
                  className={inputStyle}
                  required
                />
              </label>
            ))}

            <label className="text-sm font-medium">
              Prior Approval Reference (Optional)
              <input
                value={form.prior_approval_ref}
                onChange={event =>
                  updateField('prior_approval_ref', event.target.value)
                }
                className={inputStyle}
                placeholder="Approval reference"
              />
            </label>

            <label className="text-sm font-medium">
              Manager Note (Optional)
              <input
                value={form.manager_note}
                onChange={event =>
                  updateField('manager_note', event.target.value)
                }
                className={inputStyle}
                placeholder="Additional information"
              />
            </label>
          </div>

          
          <div className="mt-6">
            <h4 className="text-sm font-semibold mb-3">
              Receipt / Bill Information
            </h4>

            {/* PDF Upload */}
            <div className="border-2 border-dashed border-slate-300 rounded-xl p-6 text-center bg-slate-50 hover:border-blue-400 transition-colors">

              {uploading ? (
                <Loader2
                  size={36}
                  className="mx-auto text-blue-600 animate-spin mb-3"
                />
              ) : (
                <UploadCloud
                  size={36}
                  className="mx-auto text-blue-600 mb-3"
                />
              )}

              <h4 className="font-semibold text-slate-700">
                {uploading
                  ? 'Extracting receipt text...'
                  : 'Upload Expense Receipt'}
              </h4>

              <p className="text-sm text-slate-500 mt-2">
                Upload a PDF receipt to automatically extract its text.
              </p>

              <p className="text-xs text-slate-400 mt-1">
                PDF files only · Maximum 10 MB
              </p>

              <label
                className={`inline-flex items-center gap-2 mt-4 bg-blue-600 text-white px-5 py-2.5 rounded-lg font-medium text-sm ${
                  uploading || loading
                    ? 'opacity-50 cursor-not-allowed'
                    : 'hover:bg-blue-700 cursor-pointer'
                }`}
              >
                <UploadCloud size={18} />

                {uploading ? 'Processing...' : 'Choose PDF File'}

                <input
                  type="file"
                  accept=".pdf,application/pdf"
                  onChange={handlePdfUpload}
                  disabled={uploading || loading}
                  className="sr-only"
                />
              </label>
            </div>

            {/* Successful upload */}
            {uploadedFile && (
              <div
                role="status"
                className="mt-3 flex items-center gap-3 bg-green-50 border border-green-200 rounded-lg p-4"
              >
                <FileCheck
                  className="text-green-600 shrink-0"
                  size={24}
                />

                <div className="min-w-0">
                  <p className="text-sm font-semibold text-green-700 break-all">
                    {uploadedFile}
                  </p>

                  <p className="text-xs text-green-600 mt-1">
                    PDF text extracted successfully.
                  </p>
                </div>

                <CircleCheck
                  className="ml-auto text-green-600 shrink-0"
                  size={20}
                />
              </div>
            )}

            {/* Upload error */}
            {uploadError && (
              <div
                role="alert"
                className="mt-3 bg-red-50 border border-red-200 rounded-lg p-4 text-red-700 text-sm"
              >
                {uploadError}
              </div>
            )}

            {/* Receipt text */}
            <label className="block text-sm font-semibold mt-5">
              {uploadedFile
                ? 'Extracted Receipt Text'
                : 'Receipt / Bill Text'}

              <textarea
                value={billText}
                onChange={event => {
                  setBillText(event.target.value)
                  setResult(null)
                }}
                rows={10}
                required
                disabled={uploading || loading}
                placeholder="Upload a PDF or paste the receipt information here..."
                className={`${inputStyle} resize-y font-mono text-sm disabled:opacity-60`}
              />
            </label>

            <p className="text-xs text-slate-500 mt-2">
              Review and edit the receipt text before analyzing your claim.
            </p>
          </div>


          {error && (
            <div role="alert" className="mt-4 bg-red-50 border border-red-200 text-red-700 rounded-lg p-4 text-sm">
              {error}
            </div>
          )}

          <button
            type="submit"
            disabled={loading || uploading}
            className="mt-6 w-full bg-blue-600 hover:bg-blue-700 disabled:opacity-50 text-white py-3 rounded-xl font-semibold flex justify-center items-center gap-2"
          >
            {loading ? (
              <>
                <Loader2 className="animate-spin" size={20} />
                Analyzing Claim...
              </>
            ) : (
              <>
                <Sparkles size={20} />
                Analyze Expense Claim
              </>
            )}
          </button>
        </form>

        {/* Analysis panel */}
        <section
          aria-live="polite"
          className="xl:col-span-2 bg-white border border-slate-200 rounded-2xl p-6 shadow-sm"
        >
          <div className="flex items-center gap-3 mb-6">
            <Sparkles className="text-blue-600" />
            <h3 className="text-lg font-bold">AI Claim Analysis</h3>
          </div>

          {!result ? (
            <div className="py-16 text-center text-slate-400">
              <FileText size={48} className="mx-auto mb-4" />
              <p className="font-medium">
                {loading ? 'Analyzing your claim...' : 'Awaiting claim submission'}
              </p>
              <p className="text-sm mt-2">
                Your expense decision and extracted details will appear here.
              </p>
            </div>
          ) : (
            <>
              <div className={`border rounded-xl p-5 ${decisionStyle}`}>
                <div className="flex items-center gap-3">
                  {approved ? (
                    <CircleCheck size={28} />
                  ) : rejected ? (
                    <CircleX size={28} />
                  ) : (
                    <AlertCircle size={28} />
                  )}

                  <h4 className="text-lg font-bold uppercase">
                    {result.decision.replaceAll('_', ' ')}
                  </h4>
                </div>

                <p className="mt-3 text-sm">{result.reason}</p>
              </div>

              <div className="grid grid-cols-2 gap-3 mt-5">
                <div className="bg-slate-50 rounded-lg p-4">
                  <p className="text-xs text-slate-500">Claim ID</p>
                  <p className="font-bold mt-1">#{result.claim_id}</p>
                </div>

                <div className="bg-slate-50 rounded-lg p-4">
                  <p className="text-xs text-slate-500">Decision Rule</p>
                  <p className="font-bold mt-1">{result.rule_id}</p>
                </div>
              </div>

              <h4 className="font-bold mt-6 mb-3">
                Extracted Bill Details
              </h4>

              <div className="divide-y divide-slate-100">
                {Object.entries(result.extracted_bill).map(([key, value]) => (
                  <div
                    key={key}
                    className="flex justify-between gap-4 py-3 text-sm"
                  >
                    <span className="text-slate-500 capitalize">
                      {key.replaceAll('_', ' ')}
                    </span>

                    <span className="font-medium text-right break-all">
                      {value === null || value === undefined
                        ? 'Not available'
                        : typeof value === 'object'
                          ? JSON.stringify(value)
                          : String(value)}
                    </span>
                  </div>
                ))}
              </div>

              <h4 className="font-bold mt-6 mb-3">
                Retrieved Policy Rules
              </h4>

              <div className="flex flex-wrap gap-2">
                {result.retrieved_rules.map(rule => (
                  <span
                    key={rule}
                    className="bg-blue-50 text-blue-700 rounded-lg px-3 py-2 text-xs font-medium"
                  >
                    {rule}
                  </span>
                ))}
              </div>
            </>
          )}
        </section>
      </div>
    </div>
  )
}

export default SubmitClaim
