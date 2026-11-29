// Extrusion volumes for a building, honouring confirmed road passages.
//
// A gate/arcade building keeps its whole outline above the passage clearance,
// while its ground storey is the outline minus the passage corridor
// (`ground_parts`, produced by adapter/scene_builder/passages.py). Buildings
// without passages return one volume, identical to the previous extrusion.

export function buildingVolumes(building) {
  const height = Math.max(0, Number(building?.height_m) || 0)
  const whole = [{ part: 'whole', polygon: building.polygon, holes: building.holes || [], base: 0, depth: height }]
  const clearance = Number(building?.passage_clearance_m)
  if (!Array.isArray(building?.ground_parts) || !(clearance > 0) || clearance >= height) return whole
  return [
    { part: 'upper', polygon: building.polygon, holes: building.holes || [], base: clearance, depth: height - clearance },
    ...building.ground_parts.map(item => ({ part: 'ground', polygon: item.polygon, holes: item.holes || [], base: 0, depth: clearance })),
  ]
}

// The same building with geometry/height replaced by one volume, for asset
// factories that read polygon/holes/height_m directly.
export function volumeBuilding(building, volume) {
  if (volume.part === 'whole') return building
  return { ...building, polygon: volume.polygon, holes: volume.holes, height_m: volume.depth, passage_volume: volume.part }
}

export function passageSummary(campus) {
  const items = Array.isArray(campus?.building_passages) ? campus.building_passages : []
  const count = status => items.filter(item => item.status === status).length
  return { total: items.length, tagged: count('tagged'), confirmed: count('confirmed'), review: count('needs_review'), rejected: count('rejected') }
}
