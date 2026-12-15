
import { useState } from 'react'
import type { FormEvent } from 'react'
import axios from 'axios'
import {
  Search,
  FileText,
  CircleCheck,
  CircleX,
  AlertCircle,
  Loader2,
  UserRound,
  CalendarDays,
  ShieldCheck,
} from 'lucide-react'

interface ClaimRecord {
  claim_id: number
  form: {
    employee_id: string
    grade: string
    trip_purpose: string
    trip_start: string
    trip_end: string
    prior_approval_ref: string | null
    submitted_on: string
  }
  decision: {
    decision: string
    rule_id: string
    reason: string
    decided_at: string
  } | null
}

function ClaimLookup() {
  const [claimId, setClaimId] = useState('')
  const [claim, setClaim] = useState<ClaimRecord | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  const handleSearch = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()

    if (loading) return

    if (!/^[1-9]\d*$/.test(claimId.trim())) {
      setError('Please enter a valid positive claim ID.')
      setClaim(null)
      return
    }

    setLoading(true)
    setError('')
    setClaim(null)

    try {
      const response = await axios.get<ClaimRecord>(
        `/api/claims/${claimId.trim()}`
      )

      setClaim(response.data)
    } catch (err: unknown) {
      if (axios.isAxiosError(err)) {
        if (err.response?.status === 404) {
          setError(`Claim #${claimId.trim()} was not found.`)
        } else {
          setError('Unable to retrieve the claim. Check the backend connection.')
        }
      } else {
        setError('An unexpected error occurred.')
      }
    } finally {
      setLoading(false)
    }
  }

  const verdict = claim?.decision?.decision

  const decisionStyle =
    verdict === 'approve'
      ? 'bg-green-50 border-green-200 text-green-700'
      : verdict === 'reject'
        ? 'bg-red-50 border-red-200 text-red-700'
        : 'bg-amber-50 border-amber-200 text-amber-700'

  return (
    <div>
      <div className="mb-6">
        <h2 className="text-2xl font-bold">Claim Lookup</h2>
        <p className="text-slate-500 mt-1">
          Retrieve previously submitted expense claims and their policy decisions.
        </p>
      </div>

      {/* Search panel */}
      <form
        onSubmit={handleSearch}
        className="bg-white border border-slate-200 rounded-2xl p-6 shadow-sm mb-6"
      >
        <label
          htmlFor="claim-id"
          className="text-sm font-semibold"
        >
          Enter Claim ID
        </label>

        <div className="flex flex-col sm:flex-row gap-3 mt-3">
          <input
            id="claim-id"
            type="text"
            inputMode="numeric"
            value={claimId}
            onChange={event => setClaimId(event.target.value)}
            placeholder="e.g. 14"
            required
            className="flex-1 min-w-0 border border-slate-300 rounded-lg px-4 py-3 outline-none focus:ring-2 focus:ring-blue-500"
          />

          <button
            type="submit"
            disabled={loading}
            className="bg-blue-600 hover:bg-blue-700 disabled:opacity-50 text-white px-6 py-3 rounded-lg font-semibold flex justify-center items-center gap-2"
          >
            {loading ? (
              <Loader2 size={20} className="animate-spin" />
            ) : (
              <Search size={20} />
            )}

            {loading ? 'Searching...' : 'Search Claim'}
          </button>
        </div>

        {error && (
          <div
            role="alert"
            className="mt-4 bg-red-50 border border-red-200 rounded-lg p-4 text-red-700 text-sm"
          >
            {error}
          </div>
        )}
      </form>

      {/* Search results */}
      <div aria-live="polite">
        {!claim ? (
          <div className="bg-white border border-slate-200 rounded-2xl p-16 text-center">
            <FileText size={48} className="mx-auto text-slate-300 mb-4" />

            <h3 className="text-lg font-semibold text-slate-600">
              {loading
                ? 'Retrieving claim...'
                : 'Search for an expense claim'}
            </h3>

            <p className="text-slate-400 text-sm mt-2">
              Enter a claim ID to view its stored details.
            </p>
          </div>
        ) : (
          <div className="grid grid-cols-1 xl:grid-cols-2 gap-6">

            {/* Employee details */}
            <section className="bg-white border border-slate-200 rounded-2xl p-6 shadow-sm">
              <div className="flex items-center gap-3 mb-6">
                <UserRound className="text-blue-600" />

                <h3 className="text-lg font-bold">
                  Claim #{claim.claim_id}
                </h3>
              </div>

              <div className="divide-y divide-slate-100">
                {[
                  ['Employee ID', claim.form.employee_id.trim()],
                  ['Employee Grade', claim.form.grade],
                  ['Trip Purpose', claim.form.trip_purpose],
                  ['Trip Start Date', claim.form.trip_start],
                  ['Trip End Date', claim.form.trip_end],
                  ['Submission Date', claim.form.submitted_on],
                  [
                    'Prior Approval',
                    claim.form.prior_approval_ref || 'Not provided',
                  ],
                ].map(([label, value]) => (
                  <div
                    key={label}
                    className="flex justify-between gap-4 py-4 text-sm"
                  >
                    <span className="text-slate-500">
                      {label}
                    </span>

                    <span className="font-semibold text-right break-all">
                      {value}
                    </span>
                  </div>
                ))}
              </div>
            </section>

            {/* Decision details */}
            <section className="bg-white border border-slate-200 rounded-2xl p-6 shadow-sm">
              <div className="flex items-center gap-3 mb-6">
                <ShieldCheck className="text-blue-600" />

                <h3 className="text-lg font-bold">
                  Policy Decision
                </h3>
              </div>

              {claim.decision ? (
                <>
                  <div className={`border rounded-xl p-5 ${decisionStyle}`}>
                    <div className="flex items-center gap-3">
                      {verdict === 'approve' ? (
                        <CircleCheck size={30} />
                      ) : verdict === 'reject' ? (
                        <CircleX size={30} />
                      ) : (
                        <AlertCircle size={30} />
                      )}

                      <h4 className="text-xl font-bold uppercase">
                        {verdict?.replaceAll('_', ' ')}
                      </h4>
                    </div>

                    <p className="mt-3 text-sm">
                      {claim.decision.reason}
                    </p>
                  </div>

                  <div className="bg-slate-50 rounded-xl p-5 mt-5">
                    <p className="text-sm text-slate-500">
                      Decision Rule
                    </p>

                    <p className="text-xl font-bold mt-1">
                      {claim.decision.rule_id}
                    </p>
                  </div>

                  <div className="flex items-center gap-3 mt-6">
                    <CalendarDays className="text-slate-400" size={20} />

                    <div>
                      <p className="text-xs text-slate-500">
                        Decision Timestamp
                      </p>

                      <p className="text-sm font-medium mt-1">
                        {new Date(
                          claim.decision.decided_at
                        ).toLocaleString('en-IN')}
                      </p>
                    </div>
                  </div>
                </>
              ) : (
                <div className="bg-amber-50 text-amber-700 rounded-xl p-5">
                  No decision has been recorded for this claim.
                </div>
              )}
            </section>
          </div>
        )}
      </div>
    </div>
  )
}

export default ClaimLookup
