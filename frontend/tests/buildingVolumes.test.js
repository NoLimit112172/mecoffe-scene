import test from 'node:test'
import assert from 'node:assert/strict'
import { buildingVolumes, volumeBuilding, passageSummary } from '../src/mecoffe/buildingVolumes.js'

const outline = [[0, 0], [20, 0], [20, 12], [0, 12], [0, 0]]
const left = [[0, 0], [8, 0], [8, 12], [0, 12], [0, 0]]
const right = [[12, 0], [20, 0], [20, 12], [12, 12], [12, 0]]

test('an ordinary building is one volume from the ground', () => {
  assert.deepEqual(buildingVolumes({ polygon: outline, height_m: 9.6 }),
    [{ part: 'whole', polygon: outline, holes: [], base: 0, depth: 9.6 }])
})

test('a gate building is lifted above the clearance with ground pieces beside the road', () => {
  const building = { polygon: outline, height_m: 9.6, passage_clearance_m: 4.5,
    ground_parts: [{ polygon: left, holes: [] }, { polygon: right, holes: [] }] }
  const [upper, ...ground] = buildingVolumes(building)
  assert.deepEqual(upper, { part: 'upper', polygon: outline, holes: [], base: 4.5, depth: 9.6 - 4.5 })
  assert.deepEqual(ground.map(v => [v.part, v.base, v.depth, v.polygon]), [['ground', 0, 4.5, left], ['ground', 0, 4.5, right]])
  const piece = volumeBuilding(building, ground[0])
  assert.equal(piece.height_m, 4.5)
  assert.equal(piece.polygon, left)
  assert.equal(volumeBuilding(building, { part: 'whole' }), building)
})

test('a canopy whose corridor covers the whole ground keeps only the raised part', () => {
  const volumes = buildingVolumes({ polygon: outline, height_m: 6, passage_clearance_m: 4, ground_parts: [] })
  assert.deepEqual(volumes.map(v => v.part), ['upper'])
})

test('invalid clearance falls back to the ordinary extrusion', () => {
  for (const clearance of [undefined, 0, -1, 9.6, 12]) {
    const volumes = buildingVolumes({ polygon: outline, height_m: 9.6, passage_clearance_m: clearance, ground_parts: [{ polygon: left }] })
    assert.deepEqual(volumes.map(v => v.part), ['whole'])
  }
})

test('passage summary counts statuses for the review list', () => {
  const campus = { building_passages: [{ status: 'tagged' }, { status: 'needs_review' }, { status: 'needs_review' }, { status: 'confirmed' }] }
  assert.deepEqual(passageSummary(campus), { total: 4, tagged: 1, confirmed: 1, review: 2, rejected: 0 })
  assert.deepEqual(passageSummary({}), { total: 0, tagged: 0, confirmed: 0, review: 0, rejected: 0 })
})
