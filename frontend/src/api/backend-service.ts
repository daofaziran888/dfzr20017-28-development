import { request } from './client'
import { moduleMeta } from '@/data/modules'
import type { ActionResult, EntryRow, OverviewResult, PageResult } from '@/data/types'

export { moduleMeta }

export async function listEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<PageResult> {
  const query = new URLSearchParams(filters)
  query.set('size', '200')
  const items: EntryRow[] = []
  for (let page = 1; ; page++) {
    query.set('page', String(page))
    const response = await request(`/api/${key}?${query}`)
    if (!response.ok) throw new Error('业务数据读取失败')
    const result: PageResult = await response.json()
    items.push(...result.items)
    if (!result.items.length || items.length >= result.total) {
      return { ...result, items, total: items.length }
    }
  }
}

export async function createEntry(
  key: string,
  values: Record<string, string>,
): Promise<ActionResult> {
  const response = await request(`/api/${key}`, {
    method: 'POST',
    body: JSON.stringify({ values }),
  })
  return await response.json()
}

export async function runAction(
  key: string,
  id: number,
  action: string,
  values: Record<string, unknown> = {},
): Promise<ActionResult> {
  const response = await request(`/api/${key}/${id}/actions`, {
    method: 'POST',
    body: JSON.stringify({ action, values }),
  })
  return await response.json()
}

export type WorkbenchRow = {
  修复记录id: number
  修复对象: string
  登记编号: string
  状态: string
  施工步骤: Array<Record<string, string>>
  开工凭据: Array<Record<string, string>>
  补件资料: Array<Record<string, string>>
  仍缺卷页: Array<Record<string, string>>
  缺页提示: string
  审批记录: Array<Record<string, string>>
  关联核查单: Array<Record<string, string>>
}

export async function fetchRestorationWorkbench(): Promise<WorkbenchRow[]> {
  const response = await request('/api/business/restoration-workbench')
  if (!response.ok) throw new Error('施工工作台读取失败')
  return await response.json()
}

export async function fetchMissingPageFlags(): Promise<WorkbenchRow[]> {
  const response = await request('/api/business/missing-page-flags')
  if (!response.ok) throw new Error('缺页标注读取失败')
  return await response.json()
}

export async function fetchPageChecks(target?: string): Promise<EntryRow[]> {
  const query = target ? `?target=${encodeURIComponent(target)}` : ''
  const response = await request(`/api/business/page-checks${query}`)
  if (!response.ok) throw new Error('缺页核查单读取失败')
  return await response.json()
}

export async function downloadEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<void> {
  const query = new URLSearchParams(filters).toString()
  const response = await request(`/api/${key}/export?${query}`)
  if (!response.ok) throw new Error('业务数据导出失败')
  const url = URL.createObjectURL(await response.blob())
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `${key}.csv`
  document.body.appendChild(anchor)
  anchor.click()
  document.body.removeChild(anchor)
  URL.revokeObjectURL(url)
}

export async function loadOverview(): Promise<OverviewResult> {
  const response = await request('/api/overview')
  if (!response.ok) throw new Error('运营概览读取失败')
  return await response.json()
}
