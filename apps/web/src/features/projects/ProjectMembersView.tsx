import { useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { ShieldCheck, UserMinus, UserPlus } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { Button } from '../../shared/ui/Button'
import { formatCount } from '../../shared/format'
import {
  invalidateProjectAndPersonalQueries,
  manageProjectMember,
  type ProjectMemberOverviewDTO,
} from './project-api'

interface ProjectMembersViewProps {
  projectId: string
  members: ProjectMemberOverviewDTO[]
  allUsers: Array<{ id: string; displayName: string; title: string }>
  canEdit: boolean
  onToast: (msg: string) => void
}

export function ProjectMembersView({
  projectId,
  members,
  allUsers,
  canEdit,
  onToast,
}: ProjectMembersViewProps) {
  const { i18n } = useTranslation()
  const isFa = !i18n.language.startsWith('en')
  const queryClient = useQueryClient()

  const [newUserId, setNewUserId] = useState('')
  const [removingUserId, setRemovingUserId] = useState<string | null>(null)
  const [reassignToUserId, setReassignToUserId] = useState('')
  const [error, setError] = useState<string | null>(null)

  const existingIds = new Set(members.map((m) => m.userId))
  const addable = allUsers.filter((u) => !existingIds.has(u.id))

  const mutation = useMutation({
    mutationFn: (payload: Record<string, unknown>) => manageProjectMember(projectId, payload),
    onSuccess: () => {
      setNewUserId('')
      setRemovingUserId(null)
      setReassignToUserId('')
      setError(null)
      invalidateProjectAndPersonalQueries(queryClient)
      onToast(isFa ? 'ترکیب اعضای پروژه به‌روزرسانی شد.' : 'Project membership updated.')
    },
    onError: (err: unknown) => setError(err instanceof Error ? err.message : 'Error'),
  })

  return (
    <div className="pv2-members">
      {canEdit && addable.length > 0 && (
        <div className="pv2-toolbar">
          <select
            aria-label={isFa ? 'انتخاب عضو جدید' : 'Select user to add'}
            value={newUserId}
            onChange={(e) => setNewUserId(e.target.value)}
          >
            <option value="">{isFa ? 'افزودن عضو داخلی مجاز…' : 'Add eligible internal member…'}</option>
            {addable.map((u) => (
              <option key={u.id} value={u.id}>{u.displayName} — {u.title}</option>
            ))}
          </select>
          <Button
            type="button"
            variant="secondary"
            size="sm"
            disabled={!newUserId || mutation.isPending}
            onClick={() => mutation.mutate({ action: 'add', userId: newUserId })}
          >
            <UserPlus size={14} />
            <span>{isFa ? 'افزودن به پروژه' : 'Add member'}</span>
          </Button>
        </div>
      )}

      {error && <p className="pv2-inline-error" role="alert">{error}</p>}

      <div className="pv2-table-wrap">
        <table className="entity-table pv2-table">
          <thead>
            <tr>
              <th>{isFa ? 'نام و سمت' : 'Member'}</th>
              <th>{isFa ? 'نقش در پروژه' : 'Role'}</th>
              <th>{isFa ? 'تیم‌ها' : 'Teams'}</th>
              <th>{isFa ? 'فعالیت‌های باز' : 'Active tasks'}</th>
              <th>{isFa ? 'بازبینی / تصمیم معلق' : 'Reviews / Decisions'}</th>
              {canEdit && <th>{isFa ? 'اقدام' : 'Action'}</th>}
            </tr>
          </thead>
          <tbody>
            {members.map((m) => (
              <tr key={m.userId}>
                <td>
                  <div className="pv2-project-name">{m.displayName}</div>
                  <div className="pv2-subtext">{m.title}</div>
                </td>
                <td>{m.roleLabel}</td>
                <td>{m.teamNames.join('، ') || '—'}</td>
                <td className="pv2-num">{formatCount(m.activeTaskCount, i18n.language)}</td>
                <td className="pv2-num">
                  {formatCount(m.pendingReviewCount, i18n.language)} / {formatCount(m.pendingDecisionCount, i18n.language)}
                </td>
                {canEdit && (
                  <td>
                    {m.isManager ? (
                      <span className="pv2-muted-inline">
                        <ShieldCheck size={14} /> {isFa ? 'مدیر' : 'Manager'}
                      </span>
                    ) : removingUserId === m.userId ? (
                      <div className="pv2-inline-actions">
                        {!m.canRemove && (
                          <select
                            value={reassignToUserId}
                            onChange={(e) => setReassignToUserId(e.target.value)}
                            aria-label={isFa ? 'واگذاری کارها به' : 'Reassign work to'}
                          >
                            <option value="">{isFa ? 'واگذاری مسئولیت‌ها به…' : 'Reassign to…'}</option>
                            {members
                              .filter((other) => other.userId !== m.userId)
                              .map((other) => (
                                <option key={other.userId} value={other.userId}>{other.displayName}</option>
                              ))}
                          </select>
                        )}
                        <Button
                          type="button"
                          variant="destructive"
                          size="sm"
                          disabled={!m.canRemove && !reassignToUserId}
                          onClick={() =>
                            mutation.mutate({
                              action: 'remove',
                              userId: m.userId,
                              ...(reassignToUserId ? { reassignToUserId } : {}),
                            })
                          }
                        >
                          {isFa ? 'تأیید حذف' : 'Confirm'}
                        </Button>
                        <Button type="button" variant="ghost" size="sm" onClick={() => setRemovingUserId(null)}>
                          {isFa ? 'لغو' : 'Cancel'}
                        </Button>
                      </div>
                    ) : (
                      <div className="pv2-inline-actions">
                        <Button
                          type="button"
                          variant="ghost"
                          size="sm"
                          onClick={() => {
                            setRemovingUserId(m.userId)
                            setReassignToUserId('')
                          }}
                          title={m.removalBlockReason ?? undefined}
                        >
                          <UserMinus size={14} />
                          <span>{isFa ? 'حذف' : 'Remove'}</span>
                        </Button>
                        {!m.canRemove && m.removalBlockReason && (
                          <span className="pv2-subtext">{m.removalBlockReason}</span>
                        )}
                      </div>
                    )}
                  </td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}
