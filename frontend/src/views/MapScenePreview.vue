<template>
  <div class="map-preview-page"><header><div><p>三维地图预览</p><h1>{{scenario?.manifest.title || campus?.title || '通用地图建模预览'}}</h1></div><nav><RouterLink v-if="scenario" :to="{path:'/mecoffe-gis',query:{scenario:scenario.manifest.id}}">GIS 模式 ↗</RouterLink><RouterLink to="/mecoffe3d/assets">素材库</RouterLink><RouterLink to="/mecoffe3d">中科大回放</RouterLink><button @click="renderer?.resetCamera()">全景</button></nav></header>
    <p v-if="scenario" class="notice" data-testid="simulation-time">尚无模拟数据 · {{dateDisplay.label}} · {{clock.timezone}}</p>
    <p v-if="!scenario" class="notice" data-testid="map-preview-notice">{{campusId === 'nus' ? 'NUS 仅用于验证建模流水线，没有模拟数据。' : '此地图仅用于验证建模流水线，没有模拟数据。'}}{{isOsm ? '楼栋与道路来自 OpenStreetMap；' : '地图来源见输入文件的许可记录；'}}缺失高度采用明确的展示默认值。</p>
    <div v-if="error" role="alert">{{error}}</div><div class="model-layout"><main ref="host" aria-label="通用地图三维模型"></main><aside v-if="campus"><h2>建模结果</h2><dl><dt>楼栋</dt><dd>{{summary.buildings}}</dd><dt>道路分段</dt><dd>{{summary.roads}}</dd><dt>原型分配记录</dt><dd>{{summary.assignments}}</dd><dt>默认高度楼栋</dt><dd>{{campus.stats.default_height_buildings}}</dd><template v-if="campus.source.overture"><dt>Overture 补充楼栋</dt><dd data-testid="overture-added">{{campus.stats.overture_buildings_added}}</dd><dt>Overture 补充高度</dt><dd>{{campus.stats.overture_heights_filled}}</dd></template></dl><p v-if="campus.source.overture">OSM 为主；Overture {{campus.source.overture.release}} 只补 OSM 没有的楼，以及 OSM 缺的高度。</p><p>未加载 MeCoffe 人物、订单、回放或地点映射。</p><section v-if="passages.total" class="passages" data-testid="building-passages"><h2>门洞楼（楼下有路）</h2><p>已按通道建模 {{passages.tagged+passages.confirmed}} 处；待确认 {{passages.review}} 处{{passages.rejected?`；已排除 ${passages.rejected} 处`:''}}。待确认的只列出，不改模型。</p><ul><li v-for="item in campus.building_passages" :key="item.id" :class="item.status"><b>{{buildingLabel(item.building_id)}}</b> · {{passageStatus[item.status]}}<br/>{{item.highway}} · 楼下 {{item.length_m}} 米 · 宽 {{item.width_m}} 米 · 净空 {{item.clearance_m}} 米（{{sourceLabel(item.clearance_source)}}）<template v-if="item.notes.length"><br/>{{item.notes.map(note=>passageNotes[note]||note).join('；')}}</template></li></ul></section><h2>选择楼栋查看</h2><template v-if="selected"><b>{{selected.building.name}}</b><p>{{selected.building.osm_id}}</p><p>{{selected.assignment?.prototype_id}}</p><p>{{selected.building.height_m}} 米 · {{selected.building.height_source}}</p><p v-if="selected.building.source_provider==='overture'">来源：Overture · {{selected.building.source_dataset}}（{{selected.building.source_license}}）</p><p>{{selected.assignment?.reason?.join('；')}}</p><p v-for="item in selectedPassages" :key="item.id" data-testid="selected-passage">楼下通道 · {{passageStatus[item.status]}} · 净空 {{item.clearance_m}} 米（{{sourceLabel(item.clearance_source)}}）</p></template><p v-else>拖动旋转、滚轮缩放，点击楼栋查看原型与高度来源。</p><details><summary>来源与许可</summary><p>{{campus.source.source_url}}</p><p>{{campus.source.downloaded_at_utc}}</p><code>{{campus.source.sha256}}</code><p>{{campus.source.attribution}} · {{campus.source.license}}</p></details></aside></div>
    <div v-if="scenario && campus" class="time-controls"><button @click="running=!running">{{running?'暂停':'播放时间'}}</button><input aria-label="模拟时间进度" type="range" :min="0" :max="scenario.manifest.simulation_time.steps" step="0.01" v-model.number="timePosition"/><span>{{dateDisplay.label}}</span></div>
    <footer><a v-if="isOsm" href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener noreferrer">© OpenStreetMap contributors</a><span v-else>{{campus?.source?.attribution || '调用方提供的地图'}}</span><span v-if="campus?.source?.overture"> · © Overture Maps Foundation</span> · 通用流水线预览，不生成智能体行为</footer></div>
</template>
<script setup>
import {computed,onMounted,onBeforeUnmount,ref,shallowRef,watch} from 'vue'
import {RouterLink} from 'vue-router'
import {MapSceneRenderer,previewMapSummary,isOpenStreetMapSource} from '../mecoffe/MapSceneRenderer.js'
import {scenarioTime} from '../mecoffe/scenario.js'
import {displayDate} from '../mecoffe/indoorMotion.js'
import {passageSummary} from '../mecoffe/buildingVolumes.js'
const props=defineProps({campusId:{type:String,required:true},scenario:{type:Object,default:null}})
const timePosition=ref(0),running=ref(false),clock=computed(()=>props.scenario?scenarioTime(props.scenario.manifest.simulation_time,timePosition.value):null)
const dateDisplay=computed(()=>props.scenario?displayDate(props.scenario.manifest.simulation_time,timePosition.value):null)
watch(timePosition,()=>renderer?.setLighting(clock.value.phase))
let timeFrame=0,lastTime=0
function tick(now){if(disposed)return;if(!running.value)lastTime=now;else if(lastTime&&now-lastTime>=200){timePosition.value=Math.min(props.scenario.manifest.simulation_time.steps,timePosition.value+(now-lastTime)/12000);if(timePosition.value>=props.scenario.manifest.simulation_time.steps)running.value=false;lastTime=now}timeFrame=requestAnimationFrame(tick)}
const host=ref(null),campus=shallowRef(null),summary=ref({}),selected=shallowRef(null),error=ref('');let renderer=null,disposed=false
const isOsm=computed(()=>isOpenStreetMapSource(campus.value?.source))
const passages=computed(()=>passageSummary(campus.value))
const passageStatus={tagged:'OSM 已标注',confirmed:'已确认',needs_review:'待确认（按形状推测）',rejected:'已排除'}
const passageNotes={'road ends inside the building outline':'道路在楼内中断','building is tagged as an open roof/carport':'该建筑标为顶棚或车棚'}
const selectedPassages=computed(()=>(campus.value?.building_passages||[]).filter(item=>item.building_id===selected.value?.building?.osm_id))
function buildingLabel(id){return campus.value?.buildings.find(item=>item.osm_id===id)?.name||id}
function sourceLabel(source){return String(source||'').startsWith('default')?'默认值，未测量':'来自 OSM 标签'}
const controller=new AbortController()
onMounted(async()=>{try{
  if(!/^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$/.test(props.campusId))throw new Error('校区 ID 无效')
  const base=`${import.meta.env.BASE_URL}mecoffe/campuses/${props.campusId}/`
  const [data,assignments]=props.scenario?[props.scenario.files['campus3d.json'],props.scenario.files['asset_assignments.json']]:await Promise.all(['campus3d.json','asset_assignments.json'].map(async name=>{const response=await fetch(base+name,{signal:controller.signal});if(!response.ok)throw new Error(`${name}: HTTP ${response.status}`);return response.json()}))
  if(disposed)return;campus.value=data;summary.value=previewMapSummary(data,assignments);document.title=`${data.title} · 建模流水线预览`
  renderer=new MapSceneRenderer({host:host.value,campus:data,assignments,onSelect:value=>{selected.value=value},onError:e=>{error.value=e.message}}).init()
  await renderer.assetReady
  if(disposed)return
  if(props.scenario){renderer.setLighting(clock.value.phase);timeFrame=requestAnimationFrame(tick)}
  if(import.meta.env.DEV)window.__mapScene=renderer
}catch(e){if(e.name!=='AbortError')error.value=e.message||String(e)}})
onBeforeUnmount(()=>{disposed=true;controller.abort();cancelAnimationFrame(timeFrame);renderer?.dispose();if(import.meta.env.DEV)delete window.__mapScene})
</script>
<style scoped>
.passages{margin:14px 0}.passages ul{margin:0;padding-left:16px}.passages li{margin-bottom:6px}.passages li.needs_review{color:#8a5a00}.passages li.rejected{color:#8b9890;text-decoration:line-through}
.time-controls{display:flex;align-items:center;gap:20px}.time-controls input{flex:1}.time-controls span{font-size:13px}
.map-preview-page{position:fixed;inset:0;display:flex;flex-direction:column;gap:14px;padding:24px;background:#edf2ec;color:#244b46;font-family:'Microsoft YaHei',sans-serif;text-align:left}header{display:flex;justify-content:space-between;align-items:center}header p{font-size:11px;letter-spacing:2px;margin:0;color:#6f8c7d}h1{font-size:24px;margin:7px 0}nav{display:flex;gap:16px;align-items:center}a{color:#277b68}button{padding:8px 16px;background:#fff;border:1px solid #cbd9cb;border-radius:6px;color:#244b46}.notice{padding:12px 16px;margin:0;background:#fff7db;border:1px solid #e5d596;border-radius:8px;font-size:13px}.model-layout{display:flex;gap:16px;min-height:0;flex:1}main{position:relative;flex:1;min-width:0;overflow:hidden;border:1px solid #d2dfd1;border-radius:12px}aside{width:280px;overflow:auto;padding:20px;background:#fff;border-radius:12px;font-size:12px;line-height:1.8}h2{font-size:15px;margin:0 0 14px}dl{display:grid;grid-template-columns:1fr auto;gap:8px}dd{margin:0;font-weight:700}code{overflow-wrap:anywhere;font-size:10px}footer{font-size:11px;color:#6c8879}@media(max-width:800px){aside{width:200px}.map-preview-page{padding:12px}header{align-items:flex-start}h1{font-size:18px}}
</style>
