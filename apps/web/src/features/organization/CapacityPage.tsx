import { useMemo, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link, useSearchParams } from 'react-router-dom'
import { ChevronLeft, ChevronRight, Plus } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { formatCount } from '../../shared/format'
import { Button } from '../../shared/ui/Button'
import { ErrorNotice, LoadingPlates } from '../../shared/ui/StateViews'
import { Toast } from '../../shared/ui/Toast'
import { AvatarInitials } from './components/AvatarInitials'
import { OrganizationLayout, useCanLoadOrgPreview } from './OrganizationLayout'
import { AllocationDialog } from './OrganizationModals'
import {
  fetchOrgCapacity,
  orgQueryKey,
  type OrgCapacityResponseDTO,
} from './organization-api'

function shiftYmd(ymd: string, deltaDays: number): string {
  const [y, m, d] = ymd.split('-').map(Number)
  const dt = new Date(Date.UTC(y, m - 1, d))
  dt.setUTCDate(dt.getUTCDate() + deltaDays)
  return dt.toISOString().slice(0, 10)
}

function weekdayKey(ymd: string): string {
  const [y, m, d] = ymd.split('-').map(Number)
  const idx = new Date(Date.UTC(y, m - 1, d)).getUTCDay()
  return ['sun', 'mon', 'tue', 'wed', 'thu', 'fri', 'sat'][idx] ?? 'sat'
}

export function CapacityPage() {
  const { t, i18n } = useTranslation()
  const canLoad = useCanLoadOrgPreview()
  const [searchParams] = useSearchParams()
  const [startDate, setStartDate] = useState<string | undefined>(undefined)
  const [span, setSpan] = useState<7 | 14 | 28>(7)
  const [teamFilter, setTeamFilter] = useState('')
  const [statusFilter, setStatusFilter] = useState(searchParams.get('filter') ?? '')
  const [dialogState, setDialogState] = useState<{
    open: boolean
    mode: 'create' | 'edit'
    initial?: OrgCapacityResponseDTO['rows'][number]['allocations'][number] | null
  }>({ open: false, mode: 'create', initial: null })
  const [toast, setToast] = useState<string | null>(null)

  const capacityQuery = useQuery({
    queryKey: orgQueryKey('capacity', startDate ?? 'default', span),
    queryFn: () => fetchOrgCapacity(startDate, span),
    enabled: canLoad,
  })

  const data = capacityQuery.data
  const holidaySet = useMemo(() => new Set((data?.holidays ?? []).map((h) => h.date)), [data])

  const filteredRows = useMemo(() => {
    if (!data) return []
    return data.rows.filter((r) => {
      if (teamFilter && !r.team_ids.includes(teamFilter)) return false
      if (statusFilter === 'over_allocated' && r.capacity.overAllocationHours <= 0) return false
      if (statusFilter === 'free' && r.capacity.remainingCapacityHours < 4) return false
      if (statusFilter === 'unknown_effort' && !r.capacity.hasUnknownEffort) return false
      return true
    })
  }, [data, teamFilter, statusFilter])

  return (
    <OrganizationLayout
      title={t('org.capacity.title')}
      description={t('org.capacity.subtitle')}
      variant="full"
      actions={
        data?.can_manage ? (
          <Button
            type="button"
            size="sm"
            onClick={() => setDialogState({ open: true, mode: 'create', initial: null })}
          >
            <Plus size={14} aria-hidden="true" />
            <span>{t('org.capacity.createAction')}</span>
          </Button>
        ) : undefined
      }
    >
      {capacityQuery.isPending ? (
        <LoadingPlates count={2} label={t('common.loading')} />
      ) : capacityQuery.isError || !data ? (
        <ErrorNotice message={t('common.unavailable')} onRetry={() => void capacityQuery.refetch()} />
      ) : (
        <>
          <div className="toolbar-row org-filter-bar">
            <div className="org-window-nav">
              <Button
                type="button"
                variant="secondary"
                size="sm"
                aria-label={t('org.capacity.prevPeriod')}
                onClick={() => setStartDate(shiftYmd(data.window.start, -span))}
              >
                <ChevronRight size={14} className="directional-icon-flip" aria-hidden="true" />
              </Button>
              <Button
                type="button"
                variant="ghost"
                size="sm"
                onClick={() => setStartDate(undefined)}
              >
                {t('org.capacity.today')}
              </Button>
              <Button
                type="button"
                variant="secondary"
                size="sm"
                aria-label={t('org.capacity.nextPeriod')}
                onClick={() => setStartDate(shiftYmd(data.window.start, span))}
              >
                <ChevronLeft size={14} className="directional-icon-flip" aria-hidden="true" />
              </Button>
              <span className="org-window-label" dir="ltr">
                {data.window.start} — {data.window.end}
              </span>
            </div>

            <div className="segment-filter" role="group" aria-label={t('org.capacity.horizon')}>
              {([7, 14, 28] as const).map((d) => (
                <button
                  key={d}
                  type="button"
                  className={span === d ? 'segment-btn is-active' : 'segment-btn'}
                  onClick={() => setSpan(d)}
                >
                  {formatCount(d, i18n.language)} {t('org.capacity.daysUnit')}
                </button>
              ))}
            </div>

            <select
              className="org-select"
              value={teamFilter}
              aria-label={t('org.teams.singular')}
              onChange={(e) => setTeamFilter(e.target.value)}
            >
              <option value="">{t('org.people.allTeams')}</option>
              {data.teams.map((tm) => (
                <option key={tm.id} value={tm.id}>{tm.name}</option>
              ))}
            </select>

            <select
              className="org-select"
              value={statusFilter}
              aria-label={t('org.people.colStatus')}
              onChange={(e) => setStatusFilter(e.target.value)}
            >
              <option value="">{t('org.people.allCapacities')}</option>
              <option value="over_allocated">{t('org.people.filterOver')}</option>
              <option value="free">{t('org.people.filterFree')}</option>
              <option value="unknown_effort">{t('org.people.filterUnknownEffort')}</option>
            </select>
          </div>

          <div className="org-timeline-wrap" role="region" aria-label={t('org.capacity.title')}>
            <table className="org-timeline-table">
              <thead>
                <tr>
                  <th className="org-sticky-col org-tl-person-col">{t('org.people.colName')}</th>
                  <th className="org-tl-load-col">{t('org.capacity.loadCol')}</th>
                  {data.window.days.map((day) => {
                    const wk = weekdayKey(day)
                    const isWorking = data.working_days.includes(wk) && !holidaySet.has(day)
                    const isToday = day === data.window.today
                    return (
                      <th
                        key={day}
                        className={[
                          'org-tl-day-col',
                          !isWorking && 'is-nonworking',
                          isToday && 'is-today',
                        ].filter(Boolean).join(' ')}
                      >
                        <span className="org-tl-wd">{t(`org.weekdaysShort.${wk}`)}</span>
                        <span className="org-tl-dt" dir="ltr">{day.slice(8)}</span>
                      </th>
                    )
                  })}
                </tr>
              </thead>
              <tbody>
                {filteredRows.map((row) => {
                  const cap = row.capacity
                  const loadLabel =
                    cap.utilizationRatio !== null
                      ? `${formatCount(Math.round(cap.utilizationRatio * 100), i18n.language)}%`
                      : t('org.capacity.zeroShort')

                  return (
                    <tr key={row.user_id}>
                      <td className="org-sticky-col org-tl-person-col">
                        <Link to={`/organization/people/${row.user_id}`} className="org-person-cell org-person-link">
                          <AvatarInitials name={row.display_name} seed={row.user_id} size="xs" />
                          <div className="org-person-meta">
                            <strong>{row.display_name}</strong>
                            <span>{row.primary_team_name ?? row.title}</span>
                          </div>
                        </Link>
                      </td>
                      <td className="org-tl-load-col">
                        <div className="org-cap-cell">
                          <span className={cap.overAllocationHours > 0 ? 'org-cap-text is-over' : 'org-cap-text'}>
                            {loadLabel}
                          </span>
                          <span className="org-cap-sub">
                            {formatCount(cap.plannedAllocationHours, i18n.language)}/{formatCount(cap.availableCapacityHours, i18n.language)}
                            {cap.hasUnknownEffort ? ' · ؟' : ''}
                          </span>
                        </div>
                      </td>
                      {data.window.days.map((day) => {
                        const wk = weekdayKey(day)
                        const isWorking = data.working_days.includes(wk) && !holidaySet.has(day)
                        const isToday = day === data.window.today
                        const dayAllocs = row.allocations.filter(
                          (a) => a.startDate <= day && a.endDate >= day,
                        )
                        const unav = row.unavailable_blocks.find(
                          (b) => b.startDate <= day && b.endDate >= day,
                        )
                        return (
                          <td
                            key={day}
                            className={[
                              'org-tl-cell',
                              !isWorking && 'is-nonworking',
                              isToday && 'is-today',
                              unav && 'is-unav',
                            ].filter(Boolean).join(' ')}
                          >
                            {unav && (
                              <span className="org-tl-chip is-unav" title={unav.reason}>
                                {t('org.capacity.leaveShort')}
                              </span>
                            )}
                            {dayAllocs.slice(0, 2).map((alloc) => (
                              <button
                                key={alloc.id}
                                type="button"
                                className={
                                  !alloc.effortKnown
                                    ? 'org-tl-chip is-unknown'
                                    : cap.overAllocationHours > 0
                                      ? 'org-tl-chip is-over'
                                      : 'org-tl-chip'
                                }
                                title={`${alloc.title} (${alloc.effortKnown ? `${alloc.hoursPerWeek}h/w` : t('org.capacity.effortUnknown')})`}
                                onClick={() => {
                                  if (data.can_manage) {
                                    setDialogState({ open: true, mode: 'edit', initial: alloc })
                                  }
                                }}
                              >
                                {alloc.effortKnown
                                  ? `${formatCount(alloc.hoursPerWeek, i18n.language)}س`
                                  : '؟'}
                              </button>
                            ))}
                          </td>
                        )
                      })}
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>

          <div className="org-tl-legend">
            <span><i className="org-dot is-alloc" /> {t('org.capacity.legendAlloc')}</span>
            <span><i className="org-dot is-over" /> {t('org.capacity.legendOver')}</span>
            <span><i className="org-dot is-unknown" /> {t('org.capacity.legendUnknown')}</span>
            <span><i className="org-dot is-unav" /> {t('org.capacity.legendLeave')}</span>
          </div>
        </>
      )}

      {dialogState.open && data && (
        <AllocationDialog
          open={dialogState.open}
          mode={dialogState.mode}
          initial={dialogState.initial}
          people={data.rows.map((r) => ({
            id: r.user_id,
            display_name: r.display_name,
            remainingHours: r.capacity.remainingCapacityHours,
          }))}
          projects={data.projects}
          defaultStart={data.window.start}
          defaultEnd={data.window.end}
          onClose={() => setDialogState({ open: false, mode: 'create', initial: null })}
          onSaved={(msg) => setToast(msg)}
        />
      )}

      {toast && <Toast message={toast} onDismiss={() => setToast(null)} />}
    </OrganizationLayout>
  )
}
