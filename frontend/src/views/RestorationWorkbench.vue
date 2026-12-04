<template>
  <section class="page" data-module="restoration-workbench">
    <header class="page-head">
      <div>
        <h2>修复施工工作台</h2>
        <p class="page-desc">
          按施工申请汇总逐工序审批去向、开工凭据与仍缺卷页；只给确已获批的工序发凭据，
          任何办理结果都可查且保留缺失卷页。
        </p>
      </div>
      <div class="page-actions">
        <button class="btn" type="button" @click="reload">刷新</button>
      </div>
    </header>

    <p v-if="state === 'error'" role="alert" class="error-text">工作台暂时无法读取。 <button class="btn" @click="reload">重试</button></p>
    <p v-else-if="state === 'loading'" role="status">正在读取施工工作台…</p>

    <div v-if="state === 'ready'" class="workbench-list">
      <article v-for="row in rows" :key="row.修复记录id" class="wb-card" data-testid="wb-card">
        <header class="wb-head">
          <div>
            <strong>#{{ row.修复记录id }} {{ row.修复对象 }}（{{ row.登记编号 || '未编号' }}）</strong>
            <span class="wb-status" :data-status="row.状态">{{ row.状态 }}</span>
          </div>
          <div class="wb-actions">
            <button class="btn primary" type="button" @click="confirmStart(row)">确认开工</button>
          </div>
        </header>

        <div class="stat-row">
          <article class="stat-card">
            <span class="stat-label">已出具开工凭据</span>
            <strong class="stat-value">{{ row.开工凭据.length }}</strong>
          </article>
          <article class="stat-card">
            <span class="stat-label">仍缺卷页</span>
            <strong class="stat-value" :class="{ 'error-text': row.仍缺卷页.length }">{{ row.仍缺卷页.length }}</strong>
          </article>
          <article class="stat-card">
            <span class="stat-label">关联核查单</span>
            <strong class="stat-value">{{ row.关联核查单.length }}</strong>
          </article>
        </div>

        <h4>施工步骤与办理去向</h4>
        <div class="table-scroll"><table class="data-table">
          <thead>
            <tr><th>工序</th><th>引用文献</th><th>卷页</th><th>审批结论</th><th>办理去向</th><th>原因</th></tr>
          </thead>
          <tbody>
            <tr v-for="step in row.施工步骤" :key="step.工序名称">
              <td>{{ step.工序名称 }}</td>
              <td>{{ step.文献标题 || '—' }}</td>
              <td>{{ step.卷号 }}第{{ step.页号 }}页</td>
              <td>{{ step.审批结论 || '未审批' }}</td>
              <td>
                <span class="dest-tag" :data-dest="step.办理去向">{{ step.办理去向 || '未办理' }}</span>
              </td>
              <td>{{ step.原因说明 || '—' }}</td>
            </tr>
            <tr v-if="!row.施工步骤.length">
              <td colspan="6" class="empty-state">该整单未拆分施工步骤</td>
            </tr>
          </tbody>
        </table></div>

        <h4>开工凭据（仅发给已获批工序）</h4>
        <ul class="cred-list">
          <li v-for="cred in row.开工凭据" :key="cred.凭据编号" data-testid="credential">
            {{ cred.凭据编号 }} ｜ {{ cred.工序名称 }} ｜ {{ cred.文献标题 || '无需文献' }}
            {{ cred.卷号 }}第{{ cred.页号 }}页 ｜ {{ cred.审批结论 }}
          </li>
          <li v-if="!row.开工凭据.length" class="empty-state">尚无已获批工序，未出具凭据</li>
        </ul>

        <h4>仍缺指定卷页</h4>
        <ul class="missing-list">
          <li v-for="(page, idx) in row.仍缺卷页" :key="idx" class="error-text">
            {{ page.文献标题 }}{{ page.卷号 }}第{{ page.页号 }}页 — {{ page.核查结论 }}：{{ page.原因说明 }}
          </li>
          <li v-if="!row.仍缺卷页.length">无缺失卷页</li>
        </ul>

        <h4>审批留痕（中断后可查原审批）</h4>
        <ol class="audit-list">
          <li v-for="(log, idx) in row.审批记录" :key="idx">
            <span class="audit-action">{{ log.动作 }}</span>
            <span class="audit-state">[{{ log.办理时状态 }}]</span>
            {{ log.说明 }}
          </li>
        </ol>
      </article>
      <p v-if="!rows.length" class="empty-state">暂无施工申请，可先在「修复保护」登记整单。</p>
    </div>
  </section>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'

import { fetchRestorationWorkbench, runAction, type WorkbenchRow } from '@/api/backend-service'

const rows = ref<WorkbenchRow[]>([])
const state = ref<'loading' | 'ready' | 'error'>('loading')
const errorMessage = ref('')

async function reload() {
  state.value = 'loading'
  errorMessage.value = ''
  try {
    rows.value = await fetchRestorationWorkbench()
    state.value = 'ready'
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '读取失败'
    state.value = 'error'
  }
}

async function confirmStart(row: WorkbenchRow) {
  errorMessage.value = ''
  const result = await runAction('restoration', row.修复记录id, '确认开工', {})
  if (!result.ok) {
    window.alert(result.message)
    return
  }
  window.alert(result.message)
  await reload()
}

onMounted(reload)
</script>

<style scoped>
.workbench-list { display: flex; flex-direction: column; gap: 16px; }
.wb-card { background: #fff; border: 1px solid var(--border); border-radius: 10px; padding: 14px 16px; }
.wb-head { display: flex; justify-content: space-between; align-items: center; margin-bottom: 10px; }
.wb-status { margin-left: 10px; font-size: 12px; padding: 2px 8px; border-radius: 999px; background: #fef3c7; color: #92400e; }
.wb-status[data-status='已确认'] { background: #dcfce7; color: #166534; }
h4 { margin: 14px 0 6px; font-size: 13px; color: #334155; }
.dest-tag { font-size: 12px; padding: 2px 8px; border-radius: 999px; }
.dest-tag[data-dest='已出具开工凭据'] { background: #dcfce7; color: #166534; }
.dest-tag[data-dest='待补页后办理'] { background: #fee2e2; color: #991b1b; }
.cred-list, .missing-list, .audit-list { margin: 0; padding-left: 18px; font-size: 13px; }
.cred-list li, .missing-list li, .audit-list li { margin-bottom: 4px; }
.audit-action { font-weight: 600; }
.audit-state { color: var(--muted); margin: 0 4px; }
</style>
