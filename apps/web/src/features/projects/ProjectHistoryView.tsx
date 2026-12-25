import { useTranslation } from 'react-i18next'
import { formatDateForCalendar } from '../../shared/calendar/jalali'
import { EmptyPlate } from '../../shared/ui/StateViews'
import type { ProjectHistoryItemDTO } from './project-api'

export function ProjectHistoryView({ items }: { items: ProjectHistoryItemDTO[] }) {
  const { i18n } = useTranslation()
  const isFa = !i18n.language.startsWith('en')
  const cal = isFa ? 'jalali' : 'gregorian'

  if (items.length === 0) {
    return (
      <EmptyPlate
        title={isFa ? 'رویدادی ثبت نشده است' : 'No history yet'}
        description={isFa ? 'تغییرات پروژه و فعالیت‌ها در این بخش نمایش داده می‌شود.' : 'Project and task changes appear here.'}
      />
    )
  }

  return (
    <ol className="pv2-history-list">
      {items.map((ev) => (
        <li key={ev.id} className="pv2-history-item">
          <div className="pv2-history-body">
            <strong>{ev.actorName}</strong>
            <span>{ev.summary}</span>
          </div>
          <time className="pv2-subtext" dateTime={ev.createdAt}>
            {formatDateForCalendar(ev.createdAt.slice(0, 10), cal, i18n.language, 'short')}
          </time>
        </li>
      ))}
    </ol>
  )
}
