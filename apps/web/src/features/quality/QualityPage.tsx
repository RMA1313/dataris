import { useState, type FormEvent } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useParams } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { apiRequest } from '../../shared/api/http'
import { formatCount, formatDateTime } from '../../shared/format'
import { Button } from '../../shared/ui/Button'
import { ConfirmDialog } from '../../shared/ui/ConfirmDialog'
import { PageHeader } from '../../shared/ui/PageHeader'
import {
  listAcceptanceDecisions,
  listQualityCapabilities,
  listQualityEvaluations,
  listQualityRuleSets,
  listQualityRules,
  qualityPrefix,
  type AcceptanceEligibility,
  type QualityEvaluationDetail,
  type QualityRule,
  type QualityRuleSet,
} from './quality-api'

type QualityTab = 'capabilities' | 'rules' | 'ruleSets' | 'evaluations' | 'acceptance'

function parseJsonObject(input: string): Record<string, unknown> | null {
  try {
    const parsed: unknown = JSON.parse(input)
    if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) return null
    return parsed as Record<string, unknown>
  } catch {
    return null
  }
}

function parseJsonArray(input: string): Record<string, unknown>[] | null {
  try {
    const parsed: unknown = JSON.parse(input)
    if (!Array.isArray(parsed)) return null
    return parsed as Record<string, unknown>[]
  } catch {
    return null
  }
}

export function QualityPage() {
  const { workspaceId = '', projectId = '' } = useParams()
  const { t, i18n } = useTranslation()
  const client = useQueryClient()
  const base = `/workspaces/${workspaceId}/projects/${projectId}`
  const apiBase = qualityPrefix(workspaceId, projectId)
  const [tab, setTab] = useState<QualityTab>('rules')

  // Rule form state
  const [ruleName, setRuleName] = useState('')
  const [ruleType, setRuleType] = useState('required')
  const [ruleScope, setRuleScope] = useState<'column' | 'dataset'>('column')
  const [columnName, setColumnName] = useState('')
  const [severity, setSeverity] = useState<'info' | 'warning' | 'error' | 'critical'>('error')
  const [ruleParams, setRuleParams] = useState('{}')
  const [ruleThreshold, setRuleThreshold] = useState('')
  const [ruleMessage, setRuleMessage] = useState('')
  const [ruleError, setRuleError] = useState('')
  const [archiveRuleTarget, setArchiveRuleTarget] = useState<QualityRule | null>(null)

  // Rule set form state
  const [ruleSetName, setRuleSetName] = useState('')
  const [ruleSetDescription, setRuleSetDescription] = useState('')
  const [bindingsText, setBindingsText] = useState('[]')
  const [ruleSetFeedback, setRuleSetFeedback] = useState('')
  const [ruleSetError, setRuleSetError] = useState('')
  const [archiveRuleSetTarget, setArchiveRuleSetTarget] = useState<QualityRuleSet | null>(null)

  // Evaluation form state
  const [evalAssetId, setEvalAssetId] = useState('')
  const [evalRuleSetId, setEvalRuleSetId] = useState('')
  const [evalRevision, setEvalRevision] = useState('1')
  const [evalFeedback, setEvalFeedback] = useState('')
  const [evalError, setEvalError] = useState('')
  const [selectedEvalId, setSelectedEvalId] = useState('')

  // Acceptance form state
  const [accAssetId, setAccAssetId] = useState('')
  const [accEvalId, setAccEvalId] = useState('')
  const [policyRef, setPolicyRef] = useState('project-acceptance-policy')
  const [policyRevision, setPolicyRevision] = useState('1')
  const [decision, setDecision] = useState<'accept' | 'reject' | 'conditional'>('accept')
  const [reason, setReason] = useState('')
  const [eligibility, setEligibility] = useState<AcceptanceEligibility | null>(null)
  const [accFeedback, setAccFeedback] = useState('')
  const [accError, setAccError] = useState('')
  const [confirmDecisionOpen, setConfirmDecisionOpen] = useState(false)

  const capabilities = useQuery({
    queryKey: ['quality-capabilities', workspaceId, projectId],
    queryFn: () => listQualityCapabilities(workspaceId, projectId),
  })
  const rules = useQuery({
    queryKey: ['quality-rules', workspaceId, projectId],
    queryFn: () => listQualityRules(workspaceId, projectId),
  })
  const ruleSets = useQuery({
    queryKey: ['quality-rule-sets', workspaceId, projectId],
    queryFn: () => listQualityRuleSets(workspaceId, projectId),
  })
  const evaluations = useQuery({
    queryKey: ['quality-evaluations', workspaceId, projectId],
    queryFn: () => listQualityEvaluations(workspaceId, projectId),
  })
  const evalDetail = useQuery({
    queryKey: ['quality-evaluation-detail', workspaceId, projectId, selectedEvalId],
    enabled: Boolean(selectedEvalId),
    queryFn: () => apiRequest<QualityEvaluationDetail>(`${apiBase}/evaluations/${selectedEvalId}`),
  })
  const decisions = useQuery({
    queryKey: ['quality-acceptance-decisions', workspaceId, projectId],
    queryFn: () => listAcceptanceDecisions(workspaceId, projectId),
  })

  const createRule = useMutation({
    mutationFn: () => {
      const parameters = parseJsonObject(ruleParams)
      if (!parameters) throw new Error(t('quality.invalidJson'))
      const threshold = ruleThreshold.trim() ? parseJsonObject(ruleThreshold) : null
      if (ruleThreshold.trim() && !threshold) throw new Error(t('quality.invalidJson'))
      return apiRequest<{ id: string; revision: number }>(`${apiBase}/rules`, {
        method: 'POST',
        body: JSON.stringify({
          name: ruleName.trim(),
          rule_type: ruleType,
          scope: ruleScope,
          column_name: ruleScope === 'column' ? (columnName.trim() || null) : null,
          severity,
          parameters,
          threshold,
          enabled: true,
        }),
      })
    },
    onSuccess: async (res) => {
      setRuleName('')
      setColumnName('')
      setRuleError('')
      setRuleMessage(`${t('common.saved')} · ${res.id} (r${res.revision})`)
      await client.invalidateQueries({ queryKey: ['quality-rules', workspaceId, projectId] })
    },
    onError: (err) => {
      setRuleMessage('')
      setRuleError(err.message)
    },
  })

  const archiveRule = useMutation({
    mutationFn: (id: string) => apiRequest(`${apiBase}/rules/${id}/archive`, { method: 'POST' }),
    onSuccess: async () => {
      setArchiveRuleTarget(null)
      await client.invalidateQueries({ queryKey: ['quality-rules', workspaceId, projectId] })
    },
    onError: (err) => {
      setArchiveRuleTarget(null)
      setRuleError(err.message)
    },
  })

  const validateRuleSet = useMutation({
    mutationFn: () => {
      const bindings = parseJsonArray(bindingsText)
      if (!bindings) throw new Error(t('quality.invalidJson'))
      return apiRequest<{ valid: boolean; errors: unknown[] }>(`${apiBase}/rule-sets/validate`, {
        method: 'POST',
        body: JSON.stringify({
          name: ruleSetName.trim() || 'validation-draft',
          description: ruleSetDescription,
          bindings,
          enabled: true,
        }),
      })
    },
    onSuccess: (res) => {
      setRuleSetError('')
      setRuleSetFeedback(res.valid ? t('quality.validResult') : `${t('quality.invalidResult')} ${JSON.stringify(res.errors)}`)
    },
    onError: (err) => {
      setRuleSetFeedback('')
      setRuleSetError(err.message)
    },
  })

  const createRuleSet = useMutation({
    mutationFn: () => {
      const bindings = parseJsonArray(bindingsText)
      if (!bindings) throw new Error(t('quality.invalidJson'))
      return apiRequest<{ id: string; revision: number }>(`${apiBase}/rule-sets`, {
        method: 'POST',
        body: JSON.stringify({
          name: ruleSetName.trim(),
          description: ruleSetDescription,
          bindings,
          enabled: true,
        }),
      })
    },
    onSuccess: async (res) => {
      setRuleSetName('')
      setRuleSetDescription('')
      setRuleSetError('')
      setRuleSetFeedback(`${t('common.saved')} · ${res.id} (r${res.revision})`)
      await client.invalidateQueries({ queryKey: ['quality-rule-sets', workspaceId, projectId] })
    },
    onError: (err) => {
      setRuleSetFeedback('')
      setRuleSetError(err.message)
    },
  })

  const archiveRuleSet = useMutation({
    mutationFn: (id: string) => apiRequest(`${apiBase}/rule-sets/${id}/archive`, { method: 'POST' }),
    onSuccess: async () => {
      setArchiveRuleSetTarget(null)
      await client.invalidateQueries({ queryKey: ['quality-rule-sets', workspaceId, projectId] })
    },
    onError: (err) => {
      setArchiveRuleSetTarget(null)
      setRuleSetError(err.message)
    },
  })

  const submitEvaluation = useMutation({
    mutationFn: () =>
      apiRequest<{ id: string; status: string }>(`${apiBase}/evaluations`, {
        method: 'POST',
        body: JSON.stringify({
          asset_id: evalAssetId.trim(),
          rule_set_id: evalRuleSetId.trim(),
          rule_set_revision: Number(evalRevision) || 1,
        }),
      }),
    onSuccess: async (res) => {
      setEvalError('')
      setEvalFeedback(t('quality.evaluationSubmitted', { status: res.status, id: res.id }))
      await client.invalidateQueries({ queryKey: ['quality-evaluations', workspaceId, projectId] })
    },
    onError: (err) => {
      setEvalFeedback('')
      setEvalError(err.message)
    },
  })

  const checkEligibility = useMutation({
    mutationFn: () =>
      apiRequest<AcceptanceEligibility>(`${apiBase}/acceptance-eligibility/${encodeURIComponent(accAssetId.trim())}/${encodeURIComponent(accEvalId.trim())}`),
    onSuccess: (res) => {
      setAccError('')
      setEligibility(res)
    },
    onError: (err) => {
      setEligibility(null)
      setAccError(err.message)
    },
  })

  const submitDecision = useMutation({
    mutationFn: () =>
      apiRequest<{ id: string; decision: string }>(`${apiBase}/acceptance-decisions`, {
        method: 'POST',
        body: JSON.stringify({
          asset_id: accAssetId.trim(),
          evaluation_id: accEvalId.trim(),
          policy_ref: policyRef.trim(),
          policy_revision: policyRevision.trim(),
          decision,
          reason: reason.trim(),
        }),
      }),
    onSuccess: async (res) => {
      setConfirmDecisionOpen(false)
      setReason('')
      setAccError('')
      setAccFeedback(`${t('common.saved')} · ${res.decision} (${res.id})`)
      await client.invalidateQueries({ queryKey: ['quality-acceptance-decisions', workspaceId, projectId] })
    },
    onError: (err) => {
      setConfirmDecisionOpen(false)
      setAccFeedback('')
      setAccError(err.message)
    },
  })

  const capItems = Array.isArray(capabilities.data?.items) ? capabilities.data.items : []
  const ruleItems = Array.isArray(rules.data?.items) ? rules.data.items : []
  const ruleSetItems = Array.isArray(ruleSets.data?.items) ? ruleSets.data.items : []
  const evaluationItems = Array.isArray(evaluations.data?.items) ? evaluations.data.items : []
  const decisionItems = Array.isArray(decisions.data?.items) ? decisions.data.items : []

  const tabs: [QualityTab, string][] = [
    ['rules', t('quality.rulesTab')],
    ['ruleSets', t('quality.ruleSetsTab')],
    ['evaluations', t('quality.evaluationsTab')],
    ['acceptance', t('quality.acceptanceTab')],
    ['capabilities', t('quality.capabilitiesTab')],
  ]

  const onRuleSubmit = (event: FormEvent) => {
    event.preventDefault()
    createRule.mutate()
  }

  return (
    <div className="page-canvas page-canvas-wide">
      <PageHeader
        breadcrumbs={[{ label: t('common.project'), to: base }, { label: t('quality.title') }]}
        title={t('quality.title')}
        description={t('quality.intro')}
      />

      <nav className="dataset-tabs" aria-label={t('quality.title')}>
        {tabs.map(([key, label]) => (
          <button
            key={key}
            type="button"
            className={tab === key ? 'selected' : ''}
            aria-current={tab === key ? 'page' : undefined}
            onClick={() => setTab(key)}
          >
            {label}
          </button>
        ))}
      </nav>

      {tab === 'capabilities' && (
        <section className="catalog-section">
          <h2>{t('quality.capabilitiesTab')}</h2>
          {capabilities.isPending ? (
            <div role="status" className="loading-panel">{t('common.loading')}</div>
          ) : capabilities.isError ? (
            <div role="alert" className="notice notice-error">{capabilities.error.message}</div>
          ) : (
            <div className="catalog-table-wrap">
              <table className="catalog-table">
                <thead>
                  <tr>
                    <th>{t('quality.ruleType')}</th>
                    <th>{t('quality.scope')}</th>
                    <th>{t('operations.status')}</th>
                  </tr>
                </thead>
                <tbody>
                  {capItems.map((cap) => (
                    <tr key={cap.id}>
                      <td><code dir="ltr">{cap.id}</code></td>
                      <td>{cap.scope ?? '—'}</td>
                      <td>
                        <span className={`operation-status ${cap.available ? 'operation-status-succeeded' : 'operation-status-cancelled'}`}>
                          {cap.available ? t('quality.available') : t('quality.unavailable')}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}

      {tab === 'rules' && (
        <>
          <form className="project-form" onSubmit={onRuleSubmit}>
            <h2>{t('quality.createRule')}</h2>
            <label>
              {t('quality.ruleName')}
              <input value={ruleName} onChange={(e) => setRuleName(e.target.value)} required maxLength={255} />
            </label>
            <div className="form-grid-two">
              <label>
                {t('quality.ruleType')}
                <select value={ruleType} onChange={(e) => setRuleType(e.target.value)}>
                  {(capItems.length ? capItems.map((c) => c.id) : ['required', 'missing_threshold', 'type', 'unique', 'allowed_values', 'numeric_range', 'temporal_range', 'pattern', 'record_count']).map((id) => (
                    <option key={id} value={id}>{id}</option>
                  ))}
                </select>
              </label>
              <label>
                {t('quality.scope')}
                <select value={ruleScope} onChange={(e) => setRuleScope(e.target.value as 'column' | 'dataset')}>
                  <option value="column">{t('quality.scopeColumn')}</option>
                  <option value="dataset">{t('quality.scopeDataset')}</option>
                </select>
              </label>
            </div>
            <div className="form-grid-two">
              {ruleScope === 'column' && (
                <label>
                  {t('quality.columnName')}
                  <input value={columnName} onChange={(e) => setColumnName(e.target.value)} dir="ltr" />
                </label>
              )}
              <label>
                {t('quality.severity')}
                <select value={severity} onChange={(e) => setSeverity(e.target.value as typeof severity)}>
                  <option value="info">info</option>
                  <option value="warning">warning</option>
                  <option value="error">error</option>
                  <option value="critical">critical</option>
                </select>
              </label>
            </div>
            <label>
              {t('quality.parametersJson')}
              <textarea value={ruleParams} onChange={(e) => setRuleParams(e.target.value)} dir="ltr" />
            </label>
            <label>
              {t('quality.thresholdJson')}
              <input value={ruleThreshold} onChange={(e) => setRuleThreshold(e.target.value)} placeholder='{"max_ratio": 0.05}' dir="ltr" />
            </label>
            <div className="form-actions">
              <Button type="submit" disabled={createRule.isPending || !ruleName.trim()}>{t('quality.createRule')}</Button>
            </div>
            {ruleMessage && <p role="status" className="notice">{ruleMessage}</p>}
            {ruleError && <p role="alert" className="notice notice-error">{ruleError}</p>}
          </form>

          <section className="catalog-section">
            <h2>{t('quality.rulesTab')} ({formatCount(ruleItems.length, i18n.language)})</h2>
            {rules.isPending ? (
              <div role="status" className="loading-panel">{t('common.loading')}</div>
            ) : rules.isError ? (
              <div role="alert" className="notice notice-error">{rules.error.message}</div>
            ) : ruleItems.length === 0 ? (
              <div className="empty-panel">{t('quality.noRules')}</div>
            ) : (
              <div className="catalog-table-wrap">
                <table className="catalog-table">
                  <thead>
                    <tr>
                      <th>{t('common.name')}</th>
                      <th>{t('quality.ruleType')}</th>
                      <th>{t('quality.revision')}</th>
                      <th>{t('catalog.details')}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {ruleItems.map((rule) => (
                      <tr key={rule.id}>
                        <td>
                          <strong>{rule.name}</strong>
                          <code dir="ltr">{rule.id}</code>
                        </td>
                        <td><bdi dir="ltr">{rule.rule_type ?? '—'}</bdi></td>
                        <td><bdi dir="ltr">{`r${rule.current_revision ?? rule.revision ?? 1}`}</bdi></td>
                        <td>
                          <Button variant="ghost" size="sm" disabled={archiveRule.isPending} onClick={() => setArchiveRuleTarget(rule)}>
                            {t('common.archive')}
                          </Button>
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

      {tab === 'ruleSets' && (
        <>
          <form
            className="project-form"
            onSubmit={(e) => {
              e.preventDefault()
              createRuleSet.mutate()
            }}
          >
            <h2>{t('quality.createRuleSet')}</h2>
            <label>
              {t('quality.ruleSetName')}
              <input value={ruleSetName} onChange={(e) => setRuleSetName(e.target.value)} required maxLength={255} />
            </label>
            <label>
              {t('common.description')}
              <input value={ruleSetDescription} onChange={(e) => setRuleSetDescription(e.target.value)} />
            </label>
            <label>
              {t('quality.bindingsJson')}
              <textarea value={bindingsText} onChange={(e) => setBindingsText(e.target.value)} dir="ltr" />
            </label>
            <div className="form-actions">
              <Button type="button" variant="secondary" disabled={validateRuleSet.isPending} onClick={() => validateRuleSet.mutate()}>
                {t('quality.validateRuleSet')}
              </Button>
              <Button type="submit" disabled={createRuleSet.isPending || !ruleSetName.trim()}>{t('quality.createRuleSet')}</Button>
            </div>
            {ruleSetFeedback && <p role="status" className="notice">{ruleSetFeedback}</p>}
            {ruleSetError && <p role="alert" className="notice notice-error">{ruleSetError}</p>}
          </form>

          <section className="catalog-section">
            <h2>{t('quality.ruleSetsTab')} ({formatCount(ruleSetItems.length, i18n.language)})</h2>
            {ruleSets.isPending ? (
              <div role="status" className="loading-panel">{t('common.loading')}</div>
            ) : ruleSets.isError ? (
              <div role="alert" className="notice notice-error">{ruleSets.error.message}</div>
            ) : ruleSetItems.length === 0 ? (
              <div className="empty-panel">{t('quality.noRuleSets')}</div>
            ) : (
              <div className="catalog-table-wrap">
                <table className="catalog-table">
                  <thead>
                    <tr>
                      <th>{t('common.name')}</th>
                      <th>{t('common.description')}</th>
                      <th>{t('quality.revision')}</th>
                      <th>{t('catalog.details')}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {ruleSetItems.map((rs) => (
                      <tr key={rs.id}>
                        <td>
                          <strong>{rs.name}</strong>
                          <code dir="ltr">{rs.id}</code>
                        </td>
                        <td>{rs.description || '—'}</td>
                        <td><bdi dir="ltr">{`r${rs.current_revision ?? rs.revision ?? 1}`}</bdi></td>
                        <td>
                          <Button variant="ghost" size="sm" disabled={archiveRuleSet.isPending} onClick={() => setArchiveRuleSetTarget(rs)}>
                            {t('common.archive')}
                          </Button>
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

      {tab === 'evaluations' && (
        <>
          <form
            className="project-form"
            onSubmit={(e) => {
              e.preventDefault()
              submitEvaluation.mutate()
            }}
          >
            <h2>{t('quality.runEvaluation')}</h2>
            <label>
              {t('quality.assetId')}
              <input value={evalAssetId} onChange={(e) => setEvalAssetId(e.target.value)} required dir="ltr" placeholder="uuid" />
            </label>
            <div className="form-grid-two">
              <label>
                {t('quality.ruleSet')}
                <input
                  value={evalRuleSetId}
                  onChange={(e) => setEvalRuleSetId(e.target.value)}
                  required
                  dir="ltr"
                  list="quality-rule-set-options"
                  placeholder="uuid"
                />
              </label>
              <datalist id="quality-rule-set-options">
                {ruleSetItems.map((rs) => (
                  <option key={rs.id} value={rs.id}>{rs.name}</option>
                ))}
              </datalist>
              <label>
                {t('quality.revision')}
                <input type="number" min="1" value={evalRevision} onChange={(e) => setEvalRevision(e.target.value)} required />
              </label>
            </div>
            <div className="form-actions">
              <Button type="submit" disabled={submitEvaluation.isPending || !evalAssetId.trim() || !evalRuleSetId.trim()}>
                {t('quality.runEvaluation')}
              </Button>
            </div>
            {evalFeedback && <p role="status" className="notice">{evalFeedback}</p>}
            {evalError && <p role="alert" className="notice notice-error">{evalError}</p>}
          </form>

          <section className="catalog-section">
            <h2>{t('quality.evaluationsTab')} ({formatCount(evaluationItems.length, i18n.language)})</h2>
            {evaluations.isPending ? (
              <div role="status" className="loading-panel">{t('common.loading')}</div>
            ) : evaluations.isError ? (
              <div role="alert" className="notice notice-error">{evaluations.error.message}</div>
            ) : evaluationItems.length === 0 ? (
              <div className="empty-panel">{t('quality.noEvaluations')}</div>
            ) : (
              <div className="catalog-table-wrap">
                <table className="catalog-table">
                  <thead>
                    <tr>
                      <th>{t('quality.evaluationId')}</th>
                      <th>{t('operations.status')}</th>
                      <th>{t('operations.created')}</th>
                      <th>{t('catalog.details')}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {evaluationItems.map((item) => (
                      <tr key={item.id}>
                        <td><code dir="ltr">{item.id}</code></td>
                        <td>
                          <span className={`operation-status operation-status-${item.status === 'succeeded' ? 'succeeded' : item.status === 'failed' ? 'failed' : 'queued'}`}>
                            {item.status ?? item.outcome ?? '—'}
                          </span>
                        </td>
                        <td>{formatDateTime(item.created_at ?? null, i18n.language)}</td>
                        <td>
                          <Button variant="ghost" size="sm" onClick={() => setSelectedEvalId(item.id)}>
                            {t('quality.inspectEvaluation')}
                          </Button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
            {selectedEvalId && (
              <div className="engineering-detail">
                <div className="inline-actions">
                  <strong>{t('quality.evaluationDetails')} · <bdi dir="ltr">{selectedEvalId}</bdi></strong>
                  <Button variant="ghost" size="sm" onClick={() => setSelectedEvalId('')}>{t('common.close')}</Button>
                </div>
                {evalDetail.isPending ? (
                  <p role="status">{t('common.loading')}</p>
                ) : evalDetail.isError ? (
                  <p role="alert" className="notice notice-error">{evalDetail.error.message}</p>
                ) : (
                  <pre dir="ltr">{JSON.stringify(evalDetail.data, null, 2)}</pre>
                )}
              </div>
            )}
          </section>
        </>
      )}

      {tab === 'acceptance' && (
        <>
          <p className="draft-banner">{t('quality.manualOnlyNote')}</p>
          <form
            className="project-form"
            onSubmit={(e) => {
              e.preventDefault()
              setConfirmDecisionOpen(true)
            }}
          >
            <h2>{t('quality.recordDecision')}</h2>
            <div className="form-grid-two">
              <label>
                {t('quality.assetId')}
                <input value={accAssetId} onChange={(e) => setAccAssetId(e.target.value)} required dir="ltr" placeholder="uuid" />
              </label>
              <label>
                {t('quality.evaluationId')}
                <input value={accEvalId} onChange={(e) => setAccEvalId(e.target.value)} required dir="ltr" placeholder="uuid" />
              </label>
            </div>
            <div className="form-actions">
              <Button
                type="button"
                variant="secondary"
                disabled={checkEligibility.isPending || !accAssetId.trim() || !accEvalId.trim()}
                onClick={() => checkEligibility.mutate()}
              >
                {t('quality.checkEligibility')}
              </Button>
            </div>
            {eligibility && (
              <div role="status" className={`notice ${eligibility.eligible ? '' : 'notice-warning'}`}>
                <strong>{eligibility.eligible ? t('quality.eligible') : t('quality.notEligible')}</strong>
                {eligibility.reasons.length > 0 && <span> · {eligibility.reasons.join(', ')}</span>}
              </div>
            )}
            <div className="form-grid-two">
              <label>
                {t('quality.policyRef')}
                <input value={policyRef} onChange={(e) => setPolicyRef(e.target.value)} required maxLength={255} dir="ltr" />
              </label>
              <label>
                {t('quality.policyRevision')}
                <input value={policyRevision} onChange={(e) => setPolicyRevision(e.target.value)} required maxLength={128} dir="ltr" />
              </label>
            </div>
            <label>
              {t('quality.decision')}
              <select value={decision} onChange={(e) => setDecision(e.target.value as typeof decision)}>
                <option value="accept">{t('quality.decisionAccept')}</option>
                <option value="conditional">{t('quality.decisionConditional')}</option>
                <option value="reject">{t('quality.decisionReject')}</option>
              </select>
            </label>
            <label>
              {t('quality.reason')}
              <textarea value={reason} onChange={(e) => setReason(e.target.value)} required maxLength={4000} />
            </label>
            <div className="form-actions">
              <Button type="submit" disabled={submitDecision.isPending || !accAssetId.trim() || !accEvalId.trim() || !reason.trim()}>
                {t('quality.recordDecision')}
              </Button>
            </div>
            {accFeedback && <p role="status" className="notice">{accFeedback}</p>}
            {accError && <p role="alert" className="notice notice-error">{accError}</p>}
          </form>

          <section className="catalog-section">
            <h2>{t('quality.acceptanceTab')} ({formatCount(decisionItems.length, i18n.language)})</h2>
            {decisions.isPending ? (
              <div role="status" className="loading-panel">{t('common.loading')}</div>
            ) : decisions.isError ? (
              <div role="alert" className="notice notice-error">{decisions.error.message}</div>
            ) : decisionItems.length === 0 ? (
              <div className="empty-panel">{t('quality.noDecisions')}</div>
            ) : (
              <div className="catalog-table-wrap">
                <table className="catalog-table">
                  <thead>
                    <tr>
                      <th>{t('quality.decision')}</th>
                      <th>{t('quality.policyRef')}</th>
                      <th>{t('quality.reason')}</th>
                      <th>{t('operations.created')}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {decisionItems.map((item) => (
                      <tr key={item.id}>
                        <td>
                          <span className={`operation-status ${item.decision === 'accept' ? 'operation-status-succeeded' : item.decision === 'reject' ? 'operation-status-failed' : 'operation-status-queued'}`}>
                            {item.decision ?? '—'}
                          </span>
                          <code dir="ltr">{item.id}</code>
                        </td>
                        <td><bdi dir="ltr">{item.policy_ref ?? '—'} · r{item.policy_revision ?? '—'}</bdi></td>
                        <td>{item.reason ?? '—'}</td>
                        <td>{formatDateTime(item.created_at ?? null, i18n.language)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        </>
      )}

      <ConfirmDialog
        open={archiveRuleTarget !== null}
        title={t('quality.archiveRuleTitle')}
        description={t('quality.archiveRuleDesc', { name: archiveRuleTarget?.name ?? '' })}
        confirmLabel={t('common.archive')}
        destructive
        pending={archiveRule.isPending}
        onCancel={() => setArchiveRuleTarget(null)}
        onConfirm={() => { if (archiveRuleTarget) archiveRule.mutate(archiveRuleTarget.id) }}
      />
      <ConfirmDialog
        open={archiveRuleSetTarget !== null}
        title={t('quality.archiveRuleSetTitle')}
        description={t('quality.archiveRuleSetDesc', { name: archiveRuleSetTarget?.name ?? '' })}
        confirmLabel={t('common.archive')}
        destructive
        pending={archiveRuleSet.isPending}
        onCancel={() => setArchiveRuleSetTarget(null)}
        onConfirm={() => { if (archiveRuleSetTarget) archiveRuleSet.mutate(archiveRuleSetTarget.id) }}
      />
      <ConfirmDialog
        open={confirmDecisionOpen}
        title={t('quality.confirmDecisionTitle')}
        description={t('quality.confirmDecisionDesc', { decision, assetId: accAssetId.trim() })}
        confirmLabel={t('quality.recordDecision')}
        destructive={decision === 'reject'}
        pending={submitDecision.isPending}
        onCancel={() => setConfirmDecisionOpen(false)}
        onConfirm={() => submitDecision.mutate()}
      />
    </div>
  )
}
