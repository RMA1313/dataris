import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useParams } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { recipesPrefix, transformationApi, transformationPrefix } from './transformations-api'
import type { AlignmentPreview, AssetOption, Configuration, Preview, Recipe, Step } from './transformations-api'
import { isOperationList, operationApi, operationPrefix } from '../operations/operations-api'
import { isItemsEnvelope } from '../../shared/api/http'
import { formatCount } from '../../shared/format'
import { ConfirmDialog } from '../../shared/ui/ConfirmDialog'
import { ProcessingSubNav } from '../../shared/ui/LifecycleSubNav'
import { PageHeader } from '../../shared/ui/PageHeader'

const empty: Configuration = { contract_version: '1.0', kind: 'silver_transformation', columns: [] }
const SUPPORTED_TYPES = new Set<Step['type']>(['string', 'boolean', 'int64', 'float64', 'decimal', 'date', 'timestamp'])
const REF_COLUMN_KEYS = ['id_column', 'label_column', 'aliases_column', 'mapping_predicate_column'] as const

export function TransformationPage({
  assetId = '',
  locationId = '',
  schemaFields = [],
}: {
  assetId?: string
  locationId?: string
  schemaFields?: Record<string, unknown>[]
}) {
  const { workspaceId = '', projectId = '' } = useParams()
  const { t, i18n } = useTranslation()
  const base = transformationPrefix(workspaceId, projectId)
  const recipeBase = recipesPrefix(workspaceId, projectId)
  const operationsBase = operationPrefix(workspaceId, projectId)
  const client = useQueryClient()

  const [asset, setAsset] = useState(assetId)
  const [location, setLocation] = useState(locationId)
  const [config, setConfig] = useState<Configuration>(() => ({
    ...empty,
    columns: schemaFields.map((field) => {
      const name = String(field.name ?? '')
      const declared = String(field.declared_type ?? 'string') as Step['type']
      return {
        source: name,
        name,
        type: SUPPORTED_TYPES.has(declared) ? declared : 'string',
        enabled: true,
      }
    }),
  }))
  const [preview, setPreview] = useState<Preview | null>(null)
  const [alignmentPreview, setAlignmentPreview] = useState<AlignmentPreview | null>(null)
  const [alignmentError, setAlignmentError] = useState('')
  const [name, setName] = useState('')
  const [description, setDescription] = useState('')
  const [recipeId, setRecipeId] = useState('')
  const [pendingArchive, setPendingArchive] = useState<Recipe | null>(null)

  const recipes = useQuery({
    queryKey: ['transformation-recipes', workspaceId, projectId],
    queryFn: async () => {
      const payload = await transformationApi<unknown>(recipeBase)
      if (!isItemsEnvelope<Recipe>(payload)) throw new Error(t('apiErrors.unavailable'))
      return payload
    },
  })
  const references = useQuery({
    queryKey: ['transformation-assets', workspaceId, projectId],
    queryFn: async () => {
      const payload = await transformationApi<unknown>(`${base}/assets`)
      if (!isItemsEnvelope<AssetOption>(payload)) throw new Error(t('apiErrors.unavailable'))
      return payload
    },
  })
  const silverOperations = useQuery({
    queryKey: ['operations', workspaceId, projectId],
    queryFn: async () => {
      const payload = await operationApi<unknown>(operationsBase)
      if (!isOperationList(payload)) throw new Error(t('apiErrors.unavailable'))
      return payload
    },
  })

  const assets = Array.isArray(references.data?.items) ? references.data.items : []
  const recipeItems = Array.isArray(recipes.data?.items) ? recipes.data.items : []
  const silverItems = isOperationList(silverOperations.data)
    ? silverOperations.data.items.filter((item) => item.type === 'silver')
    : []
  const selected = assets.find((item) => item.asset_id === asset && item.location_id === location)
  const selectedRecipe = recipeItems.find((item) => item.id === recipeId)
  const alignment = config.alignment

  const previewMutation = useMutation({
    mutationFn: () =>
      transformationApi<Preview>(`${base}/preview`, {
        method: 'POST',
        body: JSON.stringify({ asset_id: asset, location_id: location, configuration: config, rows: 25 }),
      }),
    onSuccess: setPreview,
  })
  const save = useMutation({
    mutationFn: () =>
      transformationApi<Recipe>(recipeId ? `${recipeBase}/${recipeId}` : recipeBase, {
        method: recipeId ? 'PUT' : 'POST',
        body: JSON.stringify({ name, description, configuration: config }),
      }),
    onSuccess: async (result) => {
      setRecipeId(result.id)
      await client.invalidateQueries({ queryKey: ['transformation-recipes', workspaceId, projectId] })
    },
  })
  const submit = useMutation({
    mutationFn: () =>
      operationApi<{ operation_id: string }>(`${operationsBase}/silver`, {
        method: 'POST',
        body: JSON.stringify({
          asset_id: asset,
          recipe_id: recipeId,
          recipe_revision: selectedRecipe?.revision,
        }),
      }),
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: ['operations', workspaceId, projectId] })
    },
  })
  const archive = useMutation({
    mutationFn: (id: string) => transformationApi<void>(`${recipeBase}/${id}`, { method: 'DELETE', allowEmpty: true }),
    onSuccess: async () => {
      setPendingArchive(null)
      await client.invalidateQueries({ queryKey: ['transformation-recipes', workspaceId, projectId] })
    },
  })

  function updateStep(index: number, patch: Partial<Step>) {
    setConfig((current) => ({
      ...current,
      columns: current.columns.map((step, position) => (position === index ? { ...step, ...patch } : step)),
    }))
  }

  function setKind(kind: Configuration['kind']) {
    setConfig(
      kind === 'silver_reference_alignment'
        ? {
            ...config,
            kind,
            columns: [],
            alignment: alignment ?? {
              rule_id: 'mapping',
              authority: 'project',
              provenance: 'registered-reference',
              structural_asset_id: asset,
              references: [],
              rules: [],
            },
          }
        : {
            ...config,
            kind,
            alignment: undefined,
            columns: config.columns.length
              ? config.columns
              : schemaFields.map((field) => {
                  const source = String(field.name ?? '')
                  return { source, name: source, type: 'string', enabled: true }
                }),
          },
    )
    setAlignmentPreview(null)
    setAlignmentError('')
  }

  function updateReference(patch: Partial<NonNullable<Configuration['alignment']>['references'][number]>) {
    if (!alignment) return
    setConfig({
      ...config,
      alignment: {
        ...alignment,
        references: alignment.references.map((reference, index) => (index ? reference : { ...reference, ...patch })),
      },
    })
  }

  function updateRule(index: number, patch: Partial<NonNullable<Configuration['alignment']>['rules'][number]>) {
    if (!alignment) return
    setConfig({
      ...config,
      alignment: {
        ...alignment,
        rules: alignment.rules.map((rule, position) => (position === index ? { ...rule, ...patch } : rule)),
      },
    })
  }

  function addRule() {
    if (!alignment) return
    setConfig({
      ...config,
      alignment: {
        ...alignment,
        rules: [
          ...alignment.rules,
          {
            rule_id: `mapping-${alignment.rules.length + 1}`,
            method: 'identifier',
            source_columns: [],
            reference_index: 0,
            output_column: 'canonical_id',
          },
        ],
      },
    })
  }

  async function runAlignmentPreview() {
    const reference = alignment?.references[0]
    const refLocation = assets.find((item) => item.asset_id === reference?.asset_id)
    if (!reference || !selected || !refLocation) return
    setAlignmentError('')
    try {
      const result = await transformationApi<AlignmentPreview>(`${base}/alignment-preview`, {
        method: 'POST',
        body: JSON.stringify({
          asset_id: asset,
          location_id: location,
          reference_asset_id: reference.asset_id,
          reference_location_id: refLocation.location_id,
          configuration: config,
          rows: 25,
        }),
      })
      setAlignmentPreview(result)
    } catch (error) {
      setAlignmentError(error instanceof Error ? error.message : t('apiErrors.unavailable'))
    }
  }

  return (
    <div className={assetId ? 'page-stack transformation-editor' : 'page-canvas page-canvas-wide transformation-editor'}>
      <PageHeader
        breadcrumbs={assetId ? undefined : [{ label: t('common.project'), to: `/workspaces/${workspaceId}/projects/${projectId}` }, { label: t('transformations.title') }]}
        title={t('transformations.title')}
        description={t('transformations.intro')}
      />
      {!assetId && <ProcessingSubNav workspaceId={workspaceId} projectId={projectId} />}

      <section className="catalog-section">
        <h2>{t('transformations.sourceSection')}</h2>
        {references.isError && <p role="alert">{references.error.message}</p>}
        <label>
          {t('transformations.sourceAsset')}
          <select
            value={`${asset}:${location}`}
            onChange={(event) => {
              const [nextAsset, nextLocation] = event.target.value.split(':')
              setAsset(nextAsset)
              setLocation(nextLocation)
              setPreview(null)
              setAlignmentPreview(null)
              setAlignmentError('')
            }}
          >
            <option value=":">{t('transformations.selectAsset')}</option>
            {assets
              .filter((item) => item.media_type === 'text/csv')
              .map((item) => (
                <option key={`${item.asset_id}:${item.location_id}`} value={`${item.asset_id}:${item.location_id}`}>
                  {item.name} · {item.asset_id}
                </option>
              ))}
          </select>
        </label>

        <label>
          {t('transformations.kind')}
          <select value={config.kind} onChange={(event) => setKind(event.target.value as Configuration['kind'])}>
            <option value="silver_transformation">{t('transformations.kindSilver')}</option>
            <option value="silver_semantic_transformation">{t('transformations.kindSemantic')}</option>
            <option value="silver_reference_alignment">{t('transformations.kindAlignment')}</option>
          </select>
        </label>

        <label>
          {t('transformations.encoding')}
          <select
            value={config.encoding ?? 'utf-8'}
            onChange={(event) => setConfig({ ...config, encoding: event.target.value as Configuration['encoding'] })}
          >
            <option value="utf-8">{t('transformations.encodingUtf8')}</option>
            <option value="utf-8-sig">{t('transformations.encodingUtf8Bom')}</option>
            <option value="preserve">{t('transformations.encodingPreserve')}</option>
          </select>
        </label>

        {alignment ? (
          <>
            <label>
              {t('transformations.referenceAsset')}
              <select
                value={alignment.references[0]?.asset_id ?? ''}
                onChange={(event) => {
                  const item = assets.find((entry) => entry.asset_id === event.target.value)
                  if (item) {
                    setConfig({
                      ...config,
                      alignment: {
                        ...alignment,
                        references: [
                          { asset_id: item.asset_id, version: '1', namespace: 'default', id_column: '', label_column: '' },
                        ],
                        rules: [],
                      },
                    })
                  }
                }}
              >
                <option value="">{t('transformations.selectParquetRef')}</option>
                {assets
                  .filter((item) => item.media_type === 'application/vnd.apache.parquet' && item.asset_id !== asset)
                  .map((item) => (
                    <option key={`${item.asset_id}:${item.location_id}`} value={item.asset_id}>
                      {item.name} · {item.asset_id}
                    </option>
                  ))}
              </select>
            </label>

            {alignment.references[0] &&
              REF_COLUMN_KEYS.map((key) => (
                <label key={key}>
                  {t(`transformations.refFields.${key}`)}
                  <select
                    value={alignment.references[0][key] ?? ''}
                    onChange={(event) => updateReference({ [key]: event.target.value || undefined })}
                  >
                    <option value="">—</option>
                    {(assets.find((item) => item.asset_id === alignment.references[0].asset_id)?.columns ?? []).map(
                      (column) => (
                        <option key={column}>{column}</option>
                      ),
                    )}
                  </select>
                </label>
              ))}

            {alignment.rules.map((rule, index) => (
              <article className="catalog-location" key={rule.rule_id}>
                <label>
                  {t('transformations.alignmentMethod')}
                  <select
                    value={rule.method}
                    onChange={(event) => updateRule(index, { method: event.target.value as typeof rule.method })}
                  >
                    {['identifier', 'label', 'alias', 'crosswalk', 'composite'].map((method) => (
                      <option key={method}>{method}</option>
                    ))}
                  </select>
                </label>
                <label>
                  {t('transformations.sourceColumns')}
                  <select
                    multiple
                    value={rule.source_columns}
                    onChange={(event) =>
                      updateRule(index, {
                        source_columns: [...event.target.selectedOptions].map((option) => option.value),
                      })
                    }
                  >
                    {(selected?.columns ?? []).map((column) => (
                      <option key={column}>{column}</option>
                    ))}
                  </select>
                </label>
                <label>
                  {t('transformations.refKeyColumns')}
                  <select
                    multiple
                    value={rule.reference_key_columns ?? []}
                    onChange={(event) =>
                      updateRule(index, {
                        reference_key_columns: [...event.target.selectedOptions].map((option) => option.value),
                      })
                    }
                  >
                    {(assets.find((item) => item.asset_id === alignment.references[0]?.asset_id)?.columns ?? []).map(
                      (column) => (
                        <option key={column}>{column}</option>
                      ),
                    )}
                  </select>
                </label>
                <label>
                  {t('transformations.canonicalOutput')}
                  <input
                    value={rule.output_column}
                    onChange={(event) => updateRule(index, { output_column: event.target.value })}
                  />
                </label>
                <label>
                  {t('transformations.outcomeColumn')}
                  <input
                    value={rule.outcome_column ?? ''}
                    onChange={(event) => updateRule(index, { outcome_column: event.target.value || undefined })}
                  />
                </label>
              </article>
            ))}

            <div className="form-actions">
              <button type="button" className="ui-button ui-button-secondary" onClick={addRule}>
                {t('transformations.addMappingRule')}
              </button>
            </div>

            {(['unmatched', 'ambiguous'] as const).map((key) => (
              <label key={key}>
                {t(`transformations.${key}`)}
                <select
                  value={alignment[key] ?? (key === 'unmatched' ? 'preserve' : 'unresolved')}
                  onChange={(event) => setConfig({ ...config, alignment: { ...alignment, [key]: event.target.value } })}
                >
                  {(key === 'unmatched' ? ['preserve', 'reject', 'fail'] : ['unresolved', 'reject', 'fail']).map(
                    (value) => (
                      <option key={value}>{value}</option>
                    ),
                  )}
                </select>
              </label>
            ))}

            <div className="form-actions">
              <button type="button" className="ui-button ui-button-default" disabled={!alignment.rules.length} onClick={() => void runAlignmentPreview()}>
                {t('transformations.previewMapping')}
              </button>
            </div>
            {alignmentError && <p role="alert" className="notice notice-error">{alignmentError}</p>}
          </>
        ) : (
          config.columns.map((step, index) => (
            <article className="catalog-location" key={index}>
              <label>
                {t('transformations.sourceColumn')}
                <select value={step.source} onChange={(event) => updateStep(index, { source: event.target.value })}>
                  {(selected?.columns ?? schemaFields.map((field) => String(field.name ?? ''))).map((column) => (
                    <option key={column}>{column}</option>
                  ))}
                </select>
              </label>
              <label>
                {t('transformations.outputName')}
                <input value={step.name} onChange={(event) => updateStep(index, { name: event.target.value })} />
              </label>
              <label>
                {t('transformations.type')}
                <select
                  value={step.type}
                  onChange={(event) => updateStep(index, { type: event.target.value as Step['type'] })}
                >
                  {['string', 'boolean', 'int64', 'float64', 'decimal', 'date', 'timestamp'].map((type) => (
                    <option key={type}>{type}</option>
                  ))}
                </select>
              </label>
              <label>
                <input
                  type="checkbox"
                  checked={step.trim_whitespace ?? false}
                  onChange={(event) => updateStep(index, { trim_whitespace: event.target.checked })}
                />
                {t('transformations.trimWhitespace')}
              </label>
              <label>
                {t('transformations.nullValues')}
                <input
                  value={(step.null_values ?? []).join(', ')}
                  onChange={(event) =>
                    updateStep(index, {
                      null_values: event.target.value
                        .split(',')
                        .map((value) => value.trim())
                        .filter(Boolean),
                    })
                  }
                />
              </label>
              <label>
                <input
                  type="checkbox"
                  checked={step.enabled}
                  onChange={(event) => updateStep(index, { enabled: event.target.checked })}
                />
                {t('common.enabled')}
              </label>
            </article>
          ))
        )}

        {!alignment && (
          <>
            {config.columns.map((step, index) => (
              <article className="catalog-location" key={`semantic-${index}`}>
                <label>
                  {t('transformations.sourceCode')}
                  <input
                    value={step.semantic?.mappings?.[0]?.source ?? ''}
                    onChange={(event) =>
                      updateStep(index, {
                        semantic: {
                          rule_id: step.semantic?.rule_id ?? 'code-map',
                          rule_version: step.semantic?.rule_version ?? '1',
                          authority: step.semantic?.authority ?? 'project',
                          provenance: step.semantic?.provenance ?? 'editor',
                          mappings: [
                            {
                              source: event.target.value,
                              target: step.semantic?.mappings?.[0]?.target ?? '',
                              concept_id: step.semantic?.mappings?.[0]?.concept_id,
                              match_type: 'exact',
                            },
                          ],
                        },
                      })
                    }
                  />
                </label>
                <label>
                  {t('transformations.canonicalCode')}
                  <input
                    value={step.semantic?.mappings?.[0]?.target ?? ''}
                    onChange={(event) =>
                      updateStep(index, {
                        semantic: {
                          rule_id: step.semantic?.rule_id ?? 'code-map',
                          rule_version: step.semantic?.rule_version ?? '1',
                          authority: step.semantic?.authority ?? 'project',
                          provenance: step.semantic?.provenance ?? 'editor',
                          mappings: [
                            {
                              source: step.semantic?.mappings?.[0]?.source ?? '',
                              target: event.target.value,
                              concept_id: step.semantic?.mappings?.[0]?.concept_id,
                              match_type: 'exact',
                            },
                          ],
                        },
                      })
                    }
                  />
                </label>
                <label>
                  {t('transformations.conceptId')}
                  <input
                    value={step.semantic?.mappings?.[0]?.concept_id ?? ''}
                    onChange={(event) =>
                      updateStep(index, {
                        semantic: {
                          rule_id: step.semantic?.rule_id ?? 'code-map',
                          rule_version: step.semantic?.rule_version ?? '1',
                          authority: step.semantic?.authority ?? 'project',
                          provenance: step.semantic?.provenance ?? 'editor',
                          mappings: [
                            {
                              source: step.semantic?.mappings?.[0]?.source ?? '',
                              target: step.semantic?.mappings?.[0]?.target ?? '',
                              concept_id: event.target.value,
                              match_type: 'exact',
                            },
                          ],
                        },
                      })
                    }
                  />
                </label>
                <label>
                  {t('transformations.sourceUnit')}
                  <input
                    value={step.semantic?.source_unit ?? ''}
                    onChange={(event) =>
                      updateStep(index, {
                        semantic: {
                          rule_id: step.semantic?.rule_id ?? 'unit-conversion',
                          rule_version: step.semantic?.rule_version ?? '1',
                          authority: step.semantic?.authority ?? 'project',
                          provenance: step.semantic?.provenance ?? 'editor',
                          source_unit: event.target.value,
                          target_unit: step.semantic?.target_unit,
                        },
                      })
                    }
                  />
                </label>
                <label>
                  {t('transformations.targetUnit')}
                  <input
                    value={step.semantic?.target_unit ?? ''}
                    onChange={(event) =>
                      updateStep(index, {
                        semantic: {
                          rule_id: step.semantic?.rule_id ?? 'unit-conversion',
                          rule_version: step.semantic?.rule_version ?? '1',
                          authority: step.semantic?.authority ?? 'project',
                          provenance: step.semantic?.provenance ?? 'editor',
                          source_unit: step.semantic?.source_unit ?? '',
                          target_unit: event.target.value,
                        },
                      })
                    }
                  />
                </label>
              </article>
            ))}
            <div className="form-actions">
              <button
                type="button"
                className="ui-button ui-button-secondary"
                onClick={() =>
                  setConfig({
                    ...config,
                    columns: [...config.columns, { source: '', name: '', type: 'string', enabled: true }],
                  })
                }
              >
                {t('transformations.addColumnTransform')}
              </button>
              <button
                type="button"
                className="ui-button ui-button-default"
                disabled={!asset || !location || !config.columns.length || previewMutation.isPending}
                onClick={() => previewMutation.mutate()}
              >
                {t('transformations.preview')}
              </button>
            </div>
          </>
        )}
        {previewMutation.isError && <p role="alert" className="notice notice-error">{previewMutation.error.message}</p>}
      </section>

      {preview && (
        <section className="catalog-section">
          <h2>{t('transformations.previewComparison')}</h2>
          <p>
            {t('transformations.rowsCoverage', {
              rows: formatCount(preview.sample.rows, i18n.language),
              coverage: preview.sample.coverage,
            })}
          </p>
          {preview.errors.map((error, index) => (
            <p role="alert" key={index}>
              {t('transformations.stepLabel', { step: error.step ?? '—', message: error.message })}
            </p>
          ))}
          <div className="catalog-table-wrap">
            <table className="catalog-table">
              <thead>
                <tr>
                  <th>{t('transformations.before')}</th>
                  <th>{t('transformations.after')}</th>
                </tr>
              </thead>
              <tbody>
                <tr>
                  <td>
                    <pre dir="ltr">{JSON.stringify(preview.before, null, 2)}</pre>
                  </td>
                  <td>
                    <pre dir="ltr">{JSON.stringify(preview.after, null, 2)}</pre>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </section>
      )}

      {alignmentPreview && (
        <section className="catalog-section">
          <h2>{t('transformations.mappingPreviewResults')}</h2>
          <p>
            {t('transformations.matchedCounts', {
              matched: formatCount(alignmentPreview.alignment_counts['exact match'] ?? 0, i18n.language),
              unmatched: formatCount(alignmentPreview.alignment_counts.unmatched ?? 0, i18n.language),
              ambiguous: formatCount(alignmentPreview.alignment_counts['ambiguous match'] ?? 0, i18n.language),
            })}
          </p>
          {alignmentPreview.errors.map((error, index) => (
            <p role="alert" key={index}>
              {error.message}
            </p>
          ))}
          <pre dir="ltr">{JSON.stringify(alignmentPreview.after, null, 2)}</pre>
        </section>
      )}

      <section className="catalog-section">
        <h2>{t('transformations.recipesTitle')}</h2>
        <label>
          {t('common.name')}
          <input value={name} onChange={(event) => setName(event.target.value)} />
        </label>
        <label>
          {t('common.description')}
          <input value={description} onChange={(event) => setDescription(event.target.value)} />
        </label>
        <div className="form-actions">
          <button
            type="button"
            className="ui-button ui-button-default"
            disabled={!name || (!config.columns.length && !config.alignment?.rules.length) || save.isPending}
            onClick={() => save.mutate()}
          >
            {recipeId ? t('common.save') : t('transformations.saveAsRecipe')}
          </button>
        </div>
        {save.isError && <p role="alert" className="notice notice-error">{save.error.message}</p>}
        {recipes.isError && <p role="alert" className="notice notice-error">{recipes.error.message}</p>}
        {archive.isError && <p role="alert" className="notice notice-error">{archive.error.message}</p>}
        {recipeItems.map((recipe) => (
          <article className="catalog-location" key={recipe.id}>
            <div className="recipe-row">
              <strong>
                {recipe.name} · <bdi dir="ltr">r{recipe.revision}</bdi>
              </strong>
              {recipe.description && <p>{recipe.description}</p>}
            </div>
            <div className="inline-actions">
              <button
                type="button"
                className="ui-button ui-button-secondary ui-button-sm"
                onClick={() => {
                  setRecipeId(recipe.id)
                  setName(recipe.name)
                  setDescription(recipe.description)
                  setConfig({
                    ...recipe.configuration,
                    columns: recipe.configuration.columns.map((step) => ({ ...step, enabled: step.enabled ?? true })),
                  })
                  setPreview(null)
                  setAlignmentPreview(null)
                  setAlignmentError('')
                }}
              >
                {t('common.load')}
              </button>
              <button
                type="button"
                className="ui-button ui-button-ghost ui-button-sm"
                disabled={archive.isPending}
                onClick={() => setPendingArchive(recipe)}
              >
                {t('common.archive')}
              </button>
            </div>
          </article>
        ))}
      </section>

      <section className="catalog-section">
        <h2>{t('transformations.executionTitle')}</h2>
        <p>{t('transformations.executionCopy')}</p>
        <dl className="project-details">
          <dt>{t('transformations.input')}</dt>
          <dd>{selected?.name ?? '—'}</dd>
          <dt>{t('transformations.recipeAndRevision')}</dt>
          <dd>
            {selectedRecipe?.name ?? '—'} · <bdi dir="ltr">r{selectedRecipe?.revision ?? '—'}</bdi>
          </dd>
          <dt>{t('transformations.refDependencies')}</dt>
          <dd>
            {alignment?.references
              .map((reference) => assets.find((item) => item.asset_id === reference.asset_id)?.name ?? reference.asset_id)
              .join(', ') || t('common.none')}
          </dd>
        </dl>
        <p role="status" className="muted-copy">{t('transformations.submissionUnavailable')}</p>
        <div className="form-actions">
          <button type="button" className="ui-button ui-button-secondary" disabled title={t('transformations.runDisabledTitle')}>
            {t('transformations.runRecipe')}
          </button>
          <Link className="ui-button ui-button-ghost" to={operationsBase}>{t('transformations.operationHistory')}</Link>
        </div>
        {submit.isError && <p role="alert" className="notice notice-error">{submit.error.message}</p>}
        {silverOperations.isPending ? (
          <p role="status" className="muted-copy">{t('operations.loading')}</p>
        ) : silverOperations.isError ? (
          <p role="alert" className="notice notice-error">{silverOperations.error.message}</p>
        ) : (
          silverItems.map((item) => (
            <article className="operation-item-row" key={item.operation_id}>
              <div>
                <strong>{item.status}</strong> ·{' '}
                <Link to={`${operationsBase}/${item.operation_id}`}>{t('transformations.operationDetails')}</Link>
              </div>
              {item.output_asset_ids.map((output) => (
                <p key={output}>
                  <Link to={`/workspaces/${workspaceId}/projects/${projectId}/catalog/assets/${output}`}>
                    {t('transformations.outputAsset')} · <bdi dir="ltr">{output}</bdi>
                  </Link>
                </p>
              ))}
              {Object.keys(item.failure).length > 0 && <p role="alert" className="notice notice-error">{t('transformations.executionFailed')}</p>}
            </article>
          ))
        )}
      </section>

      <ConfirmDialog
        open={pendingArchive !== null}
        title={t('transformations.archiveConfirmTitle')}
        description={t('transformations.archiveConfirmDesc', { name: pendingArchive?.name ?? '' })}
        confirmLabel={t('common.archive')}
        destructive
        pending={archive.isPending}
        onCancel={() => setPendingArchive(null)}
        onConfirm={() => {
          if (pendingArchive) archive.mutate(pendingArchive.id)
        }}
      />
    </div>
  )
}
