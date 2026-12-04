<template>
  <section class="page" data-module="image-sharing">
    <header class="page-head">
      <div>
        <h2>影像共享与领用</h2>
        <p class="page-desc">
          无人机影像按调查区域分区授权：相邻项目凭影像编号不能通过权限确认；
          地质调查通过调查影像领用单取得正式签用资格，原图须先占用本班唯一处理时段。
        </p>
      </div>
      <div class="page-actions">
        <RouterLink class="btn" v-for="link in moduleLinks" :key="link.path" :to="link.path">
          {{ link.label }}
        </RouterLink>
      </div>
    </header>

    <!-- 共享页权限确认 -->
    <h3>影像共享页权限确认（查看 / 下载）</h3>
    <form class="filter-bar" @submit.prevent="runAccessCheck">
      <label class="filter-item">
        <span>影像材料 ID</span>
        <input v-model="accessForm.materialId" data-testid="access-material-id" placeholder="如 3（FIL-331-A3）" required />
      </label>
      <label class="filter-item">
        <span>申请小组</span>
        <input v-model="accessForm.team" data-testid="access-team" placeholder="如 GS-882" required />
      </label>
      <button class="btn primary" data-testid="access-submit" type="submit">权限确认</button>
    </form>
    <p v-if="accessResult" class="status-legend" :data-pass="accessResult.passed">
      <span class="legend-item">{{ accessResult.passed ? '✅ 通过' : '⛔ 拒绝' }}：{{ accessResult.message }}</span>
    </p>

    <!-- 当前可取材料 vs 原工作副本 -->
    <h3>当前可取材料（与原低清工作副本对比）</h3>
    <form class="filter-bar" @submit.prevent="loadAvailability">
      <label class="filter-item">
        <span>架次编号</span>
        <input v-model="availabilityForm.sortie" data-testid="availability-sortie" required />
      </label>
      <label class="filter-item">
        <span>申请小组</span>
        <input v-model="availabilityForm.team" data-testid="availability-team" required />
      </label>
      <button class="btn primary" data-testid="availability-submit" type="submit">查询可取材料</button>
    </form>
    <div v-if="availability.length" class="table-scroll"><table class="data-table">
      <thead>
        <tr>
          <th>影像编号</th><th>调查区域</th><th>影像版本</th><th>清晰度</th>
          <th>片段状态</th><th>授权有效</th><th>时段占用</th><th>可取用</th><th>权限说明</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="row in availability" :key="row.影像编号" :data-testid="`availability-row-${row.影像编号}`">
          <td>{{ row.影像编号 }}</td>
          <td>{{ row.调查区域 }}</td>
          <td>{{ row.影像版本 }}</td>
          <td>{{ row.清晰度 }}</td>
          <td>{{ row.片段状态 }}</td>
          <td>{{ row.授权有效 ? '是' : '否' }}</td>
          <td>{{ row.时段占用 || '—' }}</td>
          <td>
            <strong :style="{ color: row.可取用 ? 'green' : 'red' }">
              {{ row.可取用 ? '可取' : '不可取' }}
            </strong>
          </td>
          <td>{{ row.权限说明 }}</td>
        </tr>
      </tbody>
    </table></div>

    <!-- 历史调查采用记录回查 -->
    <h3>已出具调查的影像采用记录回查</h3>
    <form class="filter-bar" @submit.prevent="loadAdoption">
      <label class="filter-item">
        <span>关联地质调查（可选）</span>
        <input v-model="adoptionSurvey" data-testid="adoption-survey" placeholder="如 geology_survey-2" />
      </label>
      <button class="btn primary" data-testid="adoption-submit" type="submit">回查采用记录</button>
    </form>
    <div v-if="adoption.length" class="table-scroll"><table class="data-table">
      <thead>
        <tr>
          <th>领用单编号</th><th>关联地质调查</th><th>架次</th><th>实际采用范围</th>
          <th>原授权编号</th><th>签用版本</th><th>领用小组</th><th>签用人</th><th>签用时间</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="row in adoption" :key="row.领用单编号" :data-testid="`adoption-row-${row.领用单编号}`">
          <td>{{ row.领用单编号 }}</td>
          <td>{{ row.关联地质调查 || '—' }}</td>
          <td>{{ row.关联架次 }}</td>
          <td>{{ row.实际采用范围 }}</td>
          <td>{{ row.原授权编号 }}</td>
          <td>{{ row.签用版本 }}</td>
          <td>{{ row.领用小组 }}</td>
          <td>{{ row.签用人 || '—' }}</td>
          <td>{{ row.签用时间 }}</td>
        </tr>
      </tbody>
    </table></div>

    <footer class="page-foot">
      <span v-if="errorMessage" class="error-text">{{ errorMessage }}</span>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'

import { fetchJson } from '@/api/client'

type AccessResult = {
  ok: boolean
  passed: boolean
  message: string
  team: string
  material: Record<string, string | number | boolean> | null
}

type AvailabilityRow = {
  影像编号: string
  调查区域: string
  影像版本: string
  清晰度: string
  片段状态: string
  授权有效: boolean
  时段占用: string
  可取用: boolean
  权限说明: string
}

type AdoptionRow = {
  领用单编号: string
  关联地质调查: string
  关联架次: string
  实际采用范围: string
  原授权编号: string
  签用授权编号: string
  签用版本: string
  领用小组: string
  签用人: string
  签用时间: string
  材料快照: { 影像编号: string; 影像版本: string; 清晰度: string }[]
}

const moduleLinks = [
  { label: '领用单工作台', path: '/image_requisition' },
  { label: '共享授权', path: '/image_grant' },
  { label: '影像材料', path: '/image_material' },
  { label: '处理时段', path: '/image_slot' },
]

const accessForm = ref({ materialId: '3', team: 'GS-882' })
const accessResult = ref<AccessResult | null>(null)
const availabilityForm = ref({ sortie: 'DR-748', team: 'GS-882' })
const availability = ref<AvailabilityRow[]>([])
const adoptionSurvey = ref('')
const adoption = ref<AdoptionRow[]>([])
const errorMessage = ref('')

async function runAccessCheck() {
  errorMessage.value = ''
  try {
    const id = Number(accessForm.value.materialId)
    const team = encodeURIComponent(accessForm.value.team.trim())
    accessResult.value = await fetchJson<AccessResult>(`/api/image-sharing/access-check/${id}?team=${team}`)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '权限确认失败'
  }
}

async function loadAvailability() {
  errorMessage.value = ''
  try {
    const sortie = encodeURIComponent(availabilityForm.value.sortie.trim())
    const team = encodeURIComponent(availabilityForm.value.team.trim())
    const payload = await fetchJson<{ items: AvailabilityRow[] }>(
      `/api/image-sharing/availability/${sortie}?team=${team}`,
    )
    availability.value = payload.items
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '可取材料查询失败'
  }
}

async function loadAdoption() {
  errorMessage.value = ''
  try {
    const query = adoptionSurvey.value.trim()
      ? `?survey=${encodeURIComponent(adoptionSurvey.value.trim())}`
      : ''
    const payload = await fetchJson<{ items: AdoptionRow[] }>(`/api/image-requisition/adoption${query}`)
    adoption.value = payload.items
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '采用记录回查失败'
  }
}

onMounted(() => {
  void loadAvailability()
  void loadAdoption()
})
</script>
