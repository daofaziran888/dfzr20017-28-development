<template>
  <section class="page" :data-module="meta.key">
    <header class="page-head">
      <div>
        <h2>{{ meta.name }}</h2>
        <p class="page-desc">{{ meta.desc }}</p>
      </div>
      <div class="page-actions">
        <button class="btn primary" data-testid="open-create" type="button" @click="openCreate">
          登记{{ meta.entity }}
        </button>
        <button class="btn" data-testid="export" type="button" @click="exportRows">
          导出{{ meta.name }}清单
        </button>
      </div>
    </header>

    <div class="stat-row">
      <article v-for="item in stats" :key="item.label" class="stat-card">
        <span class="stat-label">{{ item.label }}</span>
        <strong class="stat-value">{{ item.value }}</strong>
      </article>
    </div>

    <p class="status-legend">
      <span v-for="item in statusSummary" :key="item.status" class="legend-item">
        {{ item.status }}：{{ item.count }}
      </span>
    </p>

    <form class="filter-bar" @submit.prevent="reload">
      <label v-for="field in filterFields" :key="field" class="filter-item">
        <span>{{ field }}</span>
        <input v-model="filters[field]" :data-testid="`filter-${field}`" :placeholder="`按${field}检索`" />
      </label>
      <button class="btn" data-testid="query" type="submit">查询</button>
      <button class="btn ghost" data-testid="reset" type="button" @click="resetFilters">重置条件</button>
    </form>

    <div class="table-scroll"><table class="data-table">
      <thead>
        <tr>
          <th v-for="column in meta.fields" :key="column">{{ column }}</th>
          <th>当前状态</th>
          <th>可执行动作</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="row in rows" :key="String(row.id)" :data-testid="`row-${row.id}`" :data-status="String(row.status)">
          <td v-for="column in meta.fields" :key="column">{{ row[column] ?? '—' }}</td>
          <td>{{ row.status }}</td>
          <td class="row-actions">
            <button
              v-for="action in meta.actions"
              :key="action"
              class="link"
              type="button"
              :data-testid="`action-${row.id}-${action}`"
              @click="runAction(action, row)"
            >
              {{ action }}
            </button>
          </td>
        </tr>
        <tr v-if="!rows.length">
          <td :colspan="meta.fields.length + 2" class="empty-state">
            暂无{{ meta.name }}数据，可先登记{{ meta.entity }}
          </td>
        </tr>
      </tbody>
    </table></div>

    <div v-if="showCreate" class="modal-backdrop" data-testid="create-modal">
      <form class="modal" @submit.prevent="submitCreate">
        <h3>登记{{ meta.entity }}</h3>
        <label v-for="field in meta.fields" :key="field" class="create-field">
          <span>{{ field }}</span>
          <input v-if="!isJsonField(field)" v-model="createValues[field]" :data-testid="`create-${field}`" :required="meta.fields.slice(0, 3).includes(field)" />
          <textarea
            v-else
            v-model="createValues[field]"
            :data-testid="`create-${field}`"
            rows="4"
            :placeholder="jsonHint(field)"
          ></textarea>
        </label>
        <label v-for="field in extraJsonFields" :key="field" class="create-field">
          <span>{{ field }}（结构化 JSON）</span>
          <textarea v-model="createValues[field]" :data-testid="`create-${field}`" rows="4" :placeholder="jsonHint(field)"></textarea>
        </label>
        <p v-if="extraJsonFields.length" class="json-tip">结构化字段按 JSON 填写，留空则按空清单处理。</p>
        <div class="page-actions">
          <button class="btn" type="button" @click="showCreate = false">取消</button>
          <button class="btn primary" data-testid="submit-create" type="submit" :disabled="creating">
            {{ creating ? '提交中…' : '确认登记' }}
          </button>
        </div>
      </form>
    </div>

    <div v-if="actionModal.show" class="modal-backdrop" data-testid="action-modal">
      <form class="modal" @submit.prevent="submitAction">
        <h3>{{ actionModal.action }}</h3>
        <p class="page-desc">对象：{{ actionModal.row?.[meta.fields[0]] ?? actionModal.row?.id }}</p>
        <template v-for="field in actionJsonFields" :key="field">
          <label class="create-field">
            <span>{{ field }}（结构化 JSON，可留空）</span>
            <textarea v-model="actionValues[field]" rows="4" :placeholder="jsonHint(field)"></textarea>
          </label>
        </template>
        <template v-if="actionModal.action === '补件登记' && meta.key === 'page_check'">
          <label v-for="field in ['文献标题', '卷号', '页号', '索引编号']" :key="field" class="create-field">
            <span>{{ field }}</span>
            <input v-model="actionValues[field]" :data-testid="`supplement-${field}`" :required="field !== '索引编号'" />
          </label>
          <p class="json-tip">补件只能用原核查单登记的文献标题与页号，另一文献同页号不能通过本单。</p>
        </template>
        <label v-if="actionModal.action === '确认无需文献'" class="create-field">
          <span>免文献说明</span>
          <input v-model="actionValues['免文献说明']" data-testid="action-exempt-reason" required />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="actionModal.show = false">取消</button>
          <button class="btn primary" data-testid="submit-action" type="submit" :disabled="creating">
            {{ creating ? '提交中…' : '确认办理' }}
          </button>
        </div>
      </form>
    </div>

    <footer class="page-foot">
      <span>共 {{ total }} 条{{ meta.name }}记录</span>
      <span v-if="errorMessage" class="error-text">{{ errorMessage }}</span>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import {
  createEntry,
  downloadEntries,
  listEntries,
  moduleMeta,
  runAction as applyAction,
} from '@/api/backend-service'
import type { EntryRow } from '@/data/types'

const JSON_HINTS: Record<string, string> = {
  卷页目录: '[{"卷号":"第一卷","起页":1,"止页":50}]',
  施工步骤: '[{"工序名称":"托裱","文献标题":"甲底本","卷号":"第一卷","页号":"7"}]',
  核查项: '[{"文献标题":"甲底本","卷号":"第一卷","页号":"7"}]',
  关联工序: '[{"工序名称":"托裱","文献标题":"甲底本","卷号":"第一卷","页号":"7"}]',
  补件资料: '[{"文献标题":"甲底本","卷号":"第一卷","页号":"7"}]',
}

// 需要结构化输入、但不在表格列中的 JSON 字段。
const EXTRA_JSON_BY_MODULE: Record<string, string[]> = {
  documentation: ['卷页目录'],
  restoration: ['施工步骤'],
  page_check: ['核查项', '关联工序'],
}
const ACTION_JSON_BY_ACTION: Record<string, string[]> = {
  登记核查: ['核查项', '关联工序'],
  补件登记: [],
  编目入库: ['卷页目录'],
  确认开工: ['补件资料'],
}

const props = defineProps<{ moduleKey: string }>()
const meta = moduleMeta(props.moduleKey)
const rows = ref<EntryRow[]>([])
const total = ref(0)
const errorMessage = ref('')
const filters = ref<Record<string, string>>({})
const filterFields = meta.fields.slice(0, 3)
const showCreate = ref(false)
const creating = ref(false)
const createValues = ref<Record<string, string>>({})
const actionModal = ref<{ show: boolean; action: string; row: EntryRow | null }>({
  show: false,
  action: '',
  row: null,
})
const actionValues = ref<Record<string, string>>({})
const jsonFieldSet = new Set(meta.jsonFields ?? [])
const extraJsonFields = EXTRA_JSON_BY_MODULE[meta.key] ?? []
const actionJsonFields = computed(() => {
  const declared = ACTION_JSON_BY_ACTION[actionModal.value.action] ?? []
  return declared.filter((field) => (meta.jsonFields ?? []).includes(field))
})
const stats = computed(() => [
  { label: meta.metrics[0], value: total.value },
  { label: meta.metrics[1], value: rows.value.filter((row) => ['待确认', '待补件', '待补页', '核查中', '部分缺页'].includes(String(row.status))).length },
  {
    label: meta.metrics[2],
    value: rows.value.filter((row) => String(row.status).includes('合格') || String(row.status) === '已确认' || String(row.status).includes('无需文献')).length,
  },
])
const statusSummary = computed(() =>
  meta.statuses.map((status) => ({
    status,
    count: rows.value.filter((row) => String(row.status) === status).length,
  })),
)

function isJsonField(field: string): boolean {
  return jsonFieldSet.has(field)
}

function jsonHint(field: string): string {
  return JSON_HINTS[field] ?? '按 JSON 数组填写'
}

function resetFilters() {
  filters.value = {}
  void reload()
}

async function exportRows() {
  errorMessage.value = ''
  try {
    await downloadEntries(meta.key, filters.value)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '导出失败'
  }
}

function openCreate() {
  const allFields = [...meta.fields, ...extraJsonFields]
  createValues.value = Object.fromEntries(allFields.map((field) => [field, '']))
  errorMessage.value = ''
  showCreate.value = true
}

function buildPayload(values: Record<string, string>): Record<string, unknown> {
  const payload: Record<string, unknown> = {}
  for (const [key, raw] of Object.entries(values)) {
    if (raw === undefined || raw === '') continue
    if (jsonFieldSet.has(key) || extraJsonFields.includes(key)) {
      try {
        payload[key] = JSON.parse(raw)
      } catch {
        errorMessage.value = `字段「${key}」不是合法 JSON`
        throw new Error('JSON 格式有误')
      }
    } else {
      payload[key] = raw
    }
  }
  return payload
}

async function submitCreate() {
  creating.value = true
  errorMessage.value = ''
  try {
    const result = await createEntry(meta.key, buildPayload(createValues.value) as Record<string, string>)
    if (!result.ok) throw new Error(result.message)
    showCreate.value = false
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '登记失败'
  } finally {
    creating.value = false
  }
}

async function runAction(action: string, row: EntryRow) {
  const needsForm = (ACTION_JSON_BY_ACTION[action]?.length ?? 0) > 0
    || action === '确认无需文献'
    || (action === '补件登记' && meta.key === 'page_check')
  if (needsForm) {
    actionModal.value = { show: true, action, row }
    actionValues.value = {}
    if (action === '补件登记' && meta.key === 'page_check') {
      actionValues.value = { 文献标题: '', 卷号: '', 页号: '', 索引编号: '' }
    }
    // 登记核查时回填该单已登记的引用页，避免重复录入。
    if (action === '登记核查' && meta.key === 'page_check') {
      for (const field of ['核查项', '关联工序']) {
        const existing = (row as Record<string, unknown>)[field]
        if (existing) actionValues.value[field] = JSON.stringify(existing, null, 2)
      }
    }
    return
  }
  await doAction(action, row, {})
}

async function submitAction() {
  creating.value = true
  errorMessage.value = ''
  try {
    const values: Record<string, unknown> = {}
    for (const [key, raw] of Object.entries(actionValues.value)) {
      if (raw === '' || raw === undefined) continue
      if ((meta.jsonFields ?? []).includes(key)) {
        values[key] = JSON.parse(raw)
      } else {
        values[key] = raw
      }
    }
    const row = actionModal.value.row
    if (!row) throw new Error('未选择办理对象')
    await doAction(actionModal.value.action, row, values)
    actionModal.value.show = false
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '办理失败'
  } finally {
    creating.value = false
  }
}

async function doAction(action: string, row: EntryRow, values: Record<string, unknown>) {
  errorMessage.value = ''
  try {
    const result = await applyAction(meta.key, Number(row.id), action, values)
    if (!result.ok) throw new Error(result.message)
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '操作失败'
  }
}

let requestNumber = 0
async function reload() {
  const current = ++requestNumber
  errorMessage.value = ''
  try {
    const payload = await listEntries(meta.key, filters.value)
    if (current !== requestNumber) return
    rows.value = payload.items
    total.value = payload.total
  } catch (error) {
    if (current === requestNumber) errorMessage.value = error instanceof Error ? error.message : '业务列表读取失败'
  }
}

onMounted(reload)
</script>
