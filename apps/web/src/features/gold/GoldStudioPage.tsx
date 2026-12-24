import { useMemo, useState } from 'react'
import { useParams } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { useMutation, useQuery } from '@tanstack/react-query'
import { apiRequest, isItemsEnvelope } from '../../shared/api/http'
import { Button } from '../../shared/ui/Button'
import { ProcessingSubNav } from '../../shared/ui/LifecycleSubNav'
import { PageHeader } from '../../shared/ui/PageHeader'

type Field = { name: string; type: string }
type Asset = { asset_id: string; location_id: string; name: string; fields: Field[] }
type Input = { asset_id: string; alias: string }
type JoinCardinality = 'one_to_one' | 'one_to_many' | 'many_to_one' | 'many_to_many'
type Config = {
  contract_version: '1.0'
  kind: 'gold_integration'
  definition_id: string
  operation: 'join' | 'union'
  inputs: Input[]
  join?: {
    type: 'inner' | 'left'
    keys: { left: string; right: string }[]
    cardinality: JoinCardinality
    null_keys: 'reject' | 'report'
    unmatched: 'reject' | 'report'
    record_loss: 'reject' | 'report'
  }
  columns: { name: string; expression: { op: 'column'; input: string; name: string } }[]
  output_schema: { name: string; type: string }[]
  limits: {
    memory_limit: string
    threads: number
    max_temp_bytes: number
    max_output_rows: number
    max_execution_seconds: number
  }
}

type PreviewResult = {
  schema: Field[]
  rows: Record<string, unknown>[]
  metrics: Record<string, unknown>
  sampled: boolean
}

type GoldRecipe = {
  id: string
  name: string
  revision: number
  configuration: Config
  description: string
}

function createEmptyConfig(): Config {
  return {
    contract_version: '1.0',
    kind: 'gold_integration',
    definition_id: crypto.randomUUID(),
    operation: 'join',
    inputs: [],
    join: {
      type: 'inner',
      keys: [],
      cardinality: 'many_to_many',
      null_keys: 'report',
      unmatched: 'report',
      record_loss: 'report',
    },
    columns: [],
    output_schema: [],
    limits: {
      memory_limit: '256MB',
      threads: 1,
      max_temp_bytes: 268435456,
      max_output_rows: 10000,
      max_execution_seconds: 10,
    },
  }
}

export function GoldStudioPage() {
  const { workspaceId = '', projectId = '' } = useParams()
  const { t, i18n } = useTranslation()
  const base = `/workspaces/${workspaceId}/projects/${projectId}/gold`
  const [config, setConfig] = useState<Config>(() => createEmptyConfig())
  const [preview, setPreview] = useState<PreviewResult | null>(null)
  const [name, setName] = useState('')
  const [description, setDescription] = useState('')

  const assets = useQuery({
    queryKey: ['gold-inputs', workspaceId, projectId],
    queryFn: () => apiRequest<{ items: Asset[] }>(`${base}/inputs`, { validate: isItemsEnvelope }),
  })
  const recipes = useQuery({
    queryKey: ['gold-recipes', workspaceId, projectId],
    queryFn: () => apiRequest<{ items: GoldRecipe[] }>(`${base}/recipes`, { validate: isItemsEnvelope }),
  })
  const run = useMutation({
    mutationFn: () =>
      apiRequest<PreviewResult>(`${base}/preview`, {
        method: 'POST',
        body: JSON.stringify({ configuration: config, rows: 25 }),
      }),
    onSuccess: setPreview,
  })
  const save = useMutation({
    mutationFn: () =>
      apiRequest(`${base}/recipes`, {
        method: 'POST',
        body: JSON.stringify({ name, description, configuration: config }),
      }),
    onSuccess: () => void recipes.refetch(),
  })

  const assetItems = useMemo(
    () => (Array.isArray(assets.data?.items) ? assets.data.items : []),
    [assets.data],
  )
  const recipeItems = Array.isArray(recipes.data?.items) ? recipes.data.items : []
  const chosen = useMemo(
    () =>
      config.inputs
        .map((x) => assetItems.find((a) => a.asset_id === x.asset_id))
        .filter((x): x is Asset => Boolean(x)),
    [config.inputs, assetItems],
  )

  const add = () => {
    const item = assetItems.find((x) => !config.inputs.some((y) => y.asset_id === x.asset_id))
    if (item) {
      setConfig({
        ...config,
        inputs: [...config.inputs, { asset_id: item.asset_id, alias: `input${config.inputs.length + 1}` }],
      })
    }
  }
  const update = (index: number, value: Partial<Input>) =>
    setConfig({
      ...config,
      inputs: config.inputs.map((x, i) => (i === index ? { ...x, ...value } : x)),
    })

  return (
    <div className="page-canvas page-canvas-wide" dir={i18n.language.startsWith('fa') ? 'rtl' : 'ltr'}>
      <PageHeader
        breadcrumbs={[{ label: t('common.project'), to: `/workspaces/${workspaceId}/projects/${projectId}` }, { label: t('gold.title') }]}
        eyebrow={<bdi dir="ltr">Gold · DuckDB</bdi>}
        title={t('gold.title')}
        description={t('gold.intro')}
      />
      <ProcessingSubNav workspaceId={workspaceId} projectId={projectId} />

      <section className="catalog-section">
        <h2>{t('gold.inputsTitle')}</h2>
        <p>{t('gold.inputsCopy')}</p>
        {assets.isError && <p role="alert" className="notice notice-error">{assets.error.message}</p>}
        {config.inputs.map((item, index) => {
          const asset = assetItems.find((x) => x.asset_id === item.asset_id)
          return (
            <article className="catalog-location" key={`${item.asset_id}-${index}`}>
              <label>
                {t('gold.dataset')}
                <select value={item.asset_id} onChange={(e) => update(index, { asset_id: e.target.value })}>
                  {assetItems.map((x) => (
                    <option key={x.asset_id} value={x.asset_id}>{x.name}</option>
                  ))}
                </select>
              </label>
              <label>
                {t('gold.alias')}
                <input value={item.alias} onChange={(e) => update(index, { alias: e.target.value })} dir="ltr" />
              </label>
              <Button
                variant="secondary"
                onClick={() => setConfig({ ...config, inputs: config.inputs.filter((_, i) => i !== index) })}
              >
                {t('gold.removeInput')}
              </Button>
              <p><bdi dir="ltr">{asset?.fields.map((f) => `${f.name} (${f.type})`).join(' · ') ?? ''}</bdi></p>
            </article>
          )
        })}
        <Button
          variant="secondary"
          onClick={add}
          disabled={!assetItems.some((x) => !config.inputs.some((y) => y.asset_id === x.asset_id))}
        >
          {t('gold.addInput')}
        </Button>
      </section>

      <section className="catalog-section">
        <h2>{t('gold.composition')}</h2>
        <label>
          {t('gold.operation')}
          <select
            value={config.operation}
            onChange={(e) => setConfig({ ...config, operation: e.target.value as Config['operation'] })}
          >
            <option value="join">{t('gold.opJoin')}</option>
            <option value="union">{t('gold.opUnion')}</option>
          </select>
        </label>
        {config.operation === 'join' && (
          <>
            <label>
              {t('gold.joinType')}
              <select
                value={config.join?.type}
                onChange={(e) =>
                  setConfig({
                    ...config,
                    join: { ...config.join!, type: e.target.value as 'inner' | 'left' },
                  })
                }
              >
                <option value="inner">{t('gold.inner')}</option>
                <option value="left">{t('gold.left')}</option>
              </select>
            </label>
            <label>
              {t('gold.cardinality')}
              <select
                value={config.join?.cardinality}
                onChange={(e) =>
                  setConfig({
                    ...config,
                    join: { ...config.join!, cardinality: e.target.value as JoinCardinality },
                  })
                }
              >
                {(['one_to_one', 'one_to_many', 'many_to_one', 'many_to_many'] as const).map((x) => (
                  <option key={x} value={x}>{x}</option>
                ))}
              </select>
            </label>
            {(config.join?.keys ?? []).map((key, i) => (
              <div className="catalog-location" key={i}>
                <label>
                  {t('gold.leftKey')}
                  <select
                    value={key.left}
                    onChange={(e) =>
                      setConfig({
                        ...config,
                        join: {
                          ...config.join!,
                          keys: config.join!.keys.map((k, j) => (j === i ? { ...k, left: e.target.value } : k)),
                        },
                      })
                    }
                  >
                    {chosen[0]?.fields.map((f) => (
                      <option key={f.name} value={f.name}>{f.name}</option>
                    ))}
                  </select>
                </label>
                <label>
                  {t('gold.rightKey')}
                  <select
                    value={key.right}
                    onChange={(e) =>
                      setConfig({
                        ...config,
                        join: {
                          ...config.join!,
                          keys: config.join!.keys.map((k, j) => (j === i ? { ...k, right: e.target.value } : k)),
                        },
                      })
                    }
                  >
                    {chosen[1]?.fields.map((f) => (
                      <option key={f.name} value={f.name}>{f.name}</option>
                    ))}
                  </select>
                </label>
                <Button
                  variant="secondary"
                  onClick={() =>
                    setConfig({
                      ...config,
                      join: { ...config.join!, keys: config.join!.keys.filter((_, j) => j !== i) },
                    })
                  }
                >
                  {t('gold.removeKey')}
                </Button>
              </div>
            ))}
            <Button
              variant="secondary"
              onClick={() =>
                setConfig({
                  ...config,
                  join: {
                    ...config.join!,
                    keys: [
                      ...config.join!.keys,
                      { left: chosen[0]?.fields[0]?.name ?? '', right: chosen[1]?.fields[0]?.name ?? '' },
                    ],
                  },
                })
              }
              disabled={chosen.length < 2}
            >
              {t('gold.addKey')}
            </Button>
          </>
        )}
      </section>

      <section className="catalog-section">
        <h2>{t('gold.validationTitle')}</h2>
        <p>{t('gold.validationCopy')}</p>
        <Button disabled={config.inputs.length < 2 || run.isPending} onClick={() => run.mutate()}>
          {run.isPending ? t('gold.previewing') : t('gold.validatePreview')}
        </Button>
        {run.isError && <p role="alert" className="notice notice-error">{run.error.message}</p>}
        {preview && (
          <>
            <p role="status" className="notice">
              {preview.sampled ? t('gold.sampledObservations') : t('gold.exactMetrics')} · <bdi dir="ltr">{JSON.stringify(preview.metrics)}</bdi>
            </p>
            <h3>{t('gold.outputSchema')}</h3>
            <p><bdi dir="ltr">{preview.schema.map((f) => `${f.name} (${f.type})`).join(' · ')}</bdi></p>
            <div className="catalog-table-wrap">
              <table className="catalog-table">
                <thead>
                  <tr>{preview.schema.map((f) => <th key={f.name}><bdi dir="ltr">{f.name}</bdi></th>)}</tr>
                </thead>
                <tbody>
                  {preview.rows.map((row, i) => (
                    <tr key={i}>
                      {preview.schema.map((f) => <td key={f.name}><bdi dir="ltr">{String(row[f.name] ?? '')}</bdi></td>)}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}
      </section>

      <section className="catalog-section">
        <h2>{t('gold.recipesTitle')}</h2>
        <label>
          {t('common.name')}
          <input value={name} onChange={(e) => setName(e.target.value)} />
        </label>
        <label>
          {t('common.description')}
          <input value={description} onChange={(e) => setDescription(e.target.value)} />
        </label>
        <Button onClick={() => save.mutate()} disabled={!name || config.inputs.length < 2 || save.isPending}>
          {t('gold.saveRecipe')}
        </Button>
        {recipeItems.map((r) => (
          <article className="catalog-location" key={r.id}>
            <div className="recipe-row">
              <strong>{r.name} · <bdi dir="ltr">{`r${r.revision}`}</bdi></strong>
            </div>
            <Button
              variant="secondary"
              size="sm"
              onClick={() => {
                setConfig(r.configuration)
                setName(r.name)
                setDescription(r.description)
                setPreview(null)
              }}
            >
              {t('common.load')}
            </Button>
          </article>
        ))}
      </section>
    </div>
  )
}

