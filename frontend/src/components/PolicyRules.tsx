
import { useEffect, useState } from 'react'
import axios from 'axios'
import {
  BookOpen,
  Search,
  ShieldCheck,
  Utensils,
  Car,
  Hotel,
  TrainFront,
  FileText,
  Clock,
  Loader2,
  AlertCircle,
  RefreshCw,
  ListChecks,
} from 'lucide-react'

interface PolicyRule {
  rule_id: string
  scope: string
  condition: string
  outcome: string
  status: string
}

interface PolicyResponse {
  version: string
  total_rules: number
  active_rules: number
  reserved_rules: number
  rules: PolicyRule[]
  precedence: string
}

const categories = [
  { value: 'all_rules', label: 'All Rules' },
  { value: 'meal', label: 'Meals' },
  { value: 'cab', label: 'Cab' },
  { value: 'hotel', label: 'Hotel' },
  { value: 'train', label: 'Train' },
  { value: 'all', label: 'General' },
  { value: 'reserved', label: 'Reserved' },
]

const categoryIcons = {
  meal: Utensils,
  cab: Car,
  hotel: Hotel,
  train: TrainFront,
  all: ShieldCheck,
  reserved: Clock,
}

function PolicyRules() {
  const [data, setData] = useState<PolicyResponse | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [search, setSearch] = useState('')
  const [category, setCategory] = useState('all_rules')
  const [refresh, setRefresh] = useState(0)

  useEffect(() => {
    const controller = new AbortController()

    axios.get<PolicyResponse>('/api/policies', {
      signal: controller.signal,
    })
      .then(response => {
        if (!controller.signal.aborted) {
          setData(response.data)
          setError('')
        }
      })
      .catch(() => {
        if (!controller.signal.aborted) {
          setError('Unable to load reimbursement policies.')
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) {
          setLoading(false)
        }
      })

    return () => controller.abort()
  }, [refresh])

  const reloadPolicies = () => {
    setLoading(true)
    setError('')
    setRefresh(previous => previous + 1)
  }

  const filteredRules = (data?.rules ?? []).filter(rule => {
    const matchesCategory =
      category === 'all_rules' || rule.scope === category

    const query = search.trim().toLowerCase()

    const matchesSearch = [
      rule.rule_id,
      rule.scope,
      rule.condition,
      rule.outcome,
    ].some(value => value.toLowerCase().includes(query))

    return matchesCategory && matchesSearch
  })

  if (loading) {
    return (
      <div className="bg-white border border-slate-200 rounded-2xl p-16 text-center">
        <Loader2
          size={36}
          className="mx-auto text-blue-600 animate-spin mb-4"
        />
        <p className="text-slate-500">
          Loading policy rules...
        </p>
      </div>
    )
  }

  if (error || !data) {
    return (
      <div className="bg-red-50 border border-red-200 rounded-xl p-8 text-center">
        <AlertCircle
          size={32}
          className="mx-auto text-red-600 mb-3"
        />

        <p className="text-red-700">
          {error || 'No policy data available.'}
        </p>

        <button
          onClick={reloadPolicies}
          className="mt-4 bg-red-600 text-white px-4 py-2 rounded-lg"
        >
          Try Again
        </button>
      </div>
    )
  }

  return (
    <div>
      {/* Page heading */}
      <div className="flex flex-wrap justify-between items-center gap-4 mb-6">
        <div>
          <h2 className="text-2xl font-bold">
            Reimbursement Policies
          </h2>

          <p className="text-slate-500 mt-1">
            Explore expense reimbursement rules and compliance guidelines.
          </p>
        </div>

        <button
          onClick={reloadPolicies}
          className="flex items-center gap-2 border border-slate-200 bg-white px-4 py-2 rounded-lg text-sm hover:bg-slate-50"
        >
          <RefreshCw size={16} />
          Refresh Policies
        </button>
      </div>

      {/* Policy statistics */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4 mb-6">
        {[
          {
            label: 'Policy Version',
            value: data.version,
            icon: BookOpen,
            color: 'text-blue-600 bg-blue-50',
          },
          {
            label: 'Total Rules',
            value: data.total_rules,
            icon: FileText,
            color: 'text-indigo-600 bg-indigo-50',
          },
          {
            label: 'Active Rules',
            value: data.active_rules,
            icon: ShieldCheck,
            color: 'text-green-600 bg-green-50',
          },
          {
            label: 'Reserved Rules',
            value: data.reserved_rules,
            icon: Clock,
            color: 'text-amber-600 bg-amber-50',
          },
        ].map(({ label, value, icon: Icon, color }) => (
          <div
            key={label}
            className="bg-white border border-slate-200 rounded-xl p-5 shadow-sm"
          >
            <div className={`w-fit p-3 rounded-xl mb-4 ${color}`}>
              <Icon size={22} />
            </div>

            <p className="text-sm text-slate-500">
              {label}
            </p>

            <p className="text-3xl font-bold mt-1">
              {value}
            </p>
          </div>
        ))}
      </div>

      {/* Search and category filters */}
      <div className="bg-white border border-slate-200 rounded-xl p-5 mb-6">
        <div className="relative">
          <Search
            size={20}
            className="absolute left-4 top-3.5 text-slate-400"
          />

          <input
            value={search}
            onChange={event => setSearch(event.target.value)}
            placeholder="Search by rule ID, condition or outcome..."
            aria-label="Search policy rules"
            className="w-full border border-slate-300 rounded-lg pl-12 pr-4 py-3 outline-none focus:ring-2 focus:ring-blue-500"
          />
        </div>

        <div className="flex flex-wrap gap-2 mt-4">
          {categories.map(item => (
            <button
              key={item.value}
              onClick={() => setCategory(item.value)}
              aria-pressed={category === item.value}
              className={`px-4 py-2 rounded-lg text-sm font-medium transition ${
                category === item.value
                  ? 'bg-blue-600 text-white'
                  : 'bg-slate-100 text-slate-600 hover:bg-slate-200'
              }`}
            >
              {item.label}
            </button>
          ))}
        </div>
      </div>

      <p className="text-sm text-slate-500 mb-4">
        Showing {filteredRules.length} of {data.total_rules} rules
      </p>

      {/* Policy rule cards */}
      <div className="grid grid-cols-1 xl:grid-cols-2 gap-5">
        {filteredRules.map(rule => {
          const Icon =
            categoryIcons[
              rule.scope as keyof typeof categoryIcons
            ] || FileText

          const reserved = rule.status === 'reserved'

          return (
            <article
              key={rule.rule_id}
              className="bg-white border border-slate-200 rounded-xl p-6 shadow-sm"
            >
              <div className="flex justify-between items-start gap-3 mb-4">
                <div className="flex items-center gap-3">
                  <div className="bg-blue-50 text-blue-600 p-3 rounded-xl">
                    <Icon size={22} />
                  </div>

                  <div>
                    <h3 className="text-lg font-bold">
                      {rule.rule_id}
                    </h3>

                    <p className="text-sm text-slate-500 capitalize">
                      {rule.scope === 'all'
                        ? 'General Policy'
                        : rule.scope}
                    </p>
                  </div>
                </div>

                <span
                  className={`px-3 py-1 rounded-full text-xs font-semibold ${
                    reserved
                      ? 'bg-amber-50 text-amber-700'
                      : 'bg-green-50 text-green-700'
                  }`}
                >
                  {reserved ? 'Reserved' : 'Active'}
                </span>
              </div>

              <h4 className="text-xs uppercase font-semibold text-slate-400 mb-2">
                Policy Condition
              </h4>

              <p className="text-sm text-slate-700 leading-relaxed">
                {rule.condition}
              </p>

              {!reserved && (
                <div className="bg-slate-50 rounded-lg p-4 mt-4">
                  <h4 className="text-xs font-semibold text-slate-500 mb-2">
                    POSSIBLE OUTCOME
                  </h4>

                  <div className="flex flex-wrap gap-2 mb-2">
                    {rule.outcome.includes('reject') && (
                      <span className="bg-red-100 text-red-700 px-3 py-1 rounded-md text-xs font-semibold">
                        REJECT
                      </span>
                    )}

                    {rule.outcome.includes('needs_more_info') && (
                      <span className="bg-amber-100 text-amber-700 px-3 py-1 rounded-md text-xs font-semibold">
                        NEEDS MORE INFO
                      </span>
                    )}
                  </div>

                  <p className="text-sm text-slate-600">
                    {rule.outcome.replaceAll('_', ' ')}
                  </p>
                </div>
              )}
            </article>
          )
        })}
      </div>

      {/* No matching rules */}
      {filteredRules.length === 0 && (
        <div className="bg-white border border-slate-200 rounded-xl p-12 text-center">
          <Search
            size={36}
            className="mx-auto text-slate-300 mb-3"
          />

          <p className="text-slate-500">
            No matching policy rules found.
          </p>
        </div>
      )}

      {/* Decision precedence */}
      <section className="bg-white border border-slate-200 rounded-xl p-6 mt-6">
        <div className="flex items-center gap-3 mb-5">
          <ListChecks className="text-blue-600" />

          <h3 className="text-lg font-bold">
            Decision Precedence
          </h3>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-4 mb-5">
          <div className="bg-red-50 border border-red-200 rounded-xl p-4">
            <p className="text-xs text-red-500">
              PRIORITY 1
            </p>

            <p className="font-bold text-red-700 mt-1">
              REJECT
            </p>
          </div>

          <div className="bg-amber-50 border border-amber-200 rounded-xl p-4">
            <p className="text-xs text-amber-500">
              PRIORITY 2
            </p>

            <p className="font-bold text-amber-700 mt-1">
              NEEDS MORE INFO
            </p>
          </div>

          <div className="bg-green-50 border border-green-200 rounded-xl p-4">
            <p className="text-xs text-green-500">
              PRIORITY 3
            </p>

            <p className="font-bold text-green-700 mt-1">
              APPROVE
            </p>
          </div>
        </div>

        <div className="bg-slate-50 rounded-lg p-5 text-sm text-slate-600 whitespace-pre-wrap leading-relaxed">
          {data.precedence.replace(/[`*]/g, '')}
        </div>
      </section>
    </div>
  )
}

export default PolicyRules
