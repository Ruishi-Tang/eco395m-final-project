'use strict';

// Fixed geographic snapshots; independent of the live price database.
window.AtlasInfrastructure = (() => {
  const root = 'assets/infrastructure/';
  const version = '?v=20261208-1';
  const markup = { fields: '', pipelines: '' };
  /** Return map SVG coordinates for longitude and latitude in degrees. */
  const project = (lon, lat) => [
    600 + lon * 3.18 * Math.cos(((lat * Math.PI) / 180) * 0.38),
    300 - lat * 3.3,
  ];
  /** Return a rounded SVG coordinate pair for a [longitude, latitude] point. */
  const xy = (coordinate) =>
    project(...coordinate)
      .map((n) => n.toFixed(2))
      .join(',');
  /** Return an SVG path through geographic coordinates, optionally closing the ring. */
  const line = (coordinates, closed = false) =>
    coordinates.length ? 'M' + coordinates.map(xy).join('L') + (closed ? 'Z' : '') : '';

  /** Return SVG path data for a GeoJSON line or polygon geometry. */
  function geometryPath(geometry) {
    const c = geometry.coordinates;
    switch (geometry.type) {
      case 'LineString':
        return line(c);
      case 'MultiLineString':
        return c.map((points) => line(points)).join('');
      case 'Polygon':
        return c.map((ring) => line(ring, true)).join('');
      case 'MultiPolygon':
        return c.flatMap((polygon) => polygon.map((ring) => line(ring, true))).join('');
      default:
        return '';
    }
  }

  /** Return a fixed-size location symbol for a [longitude, latitude] coordinate. */
  function pointPath(coordinate) {
    const [x, y] = project(...coordinate);
    // A location symbol, never an estimate of a field's area.
    return `M${(x - 0.9).toFixed(2)},${y.toFixed(2)}a.9,.9 0 1,0 1.8,0a.9,.9 0 1,0 -1.8,0`;
  }

  /** Fetch and return a named local JSON asset; reject failed HTTP responses. */
  async function read(name) {
    const response = await fetch(root + name + version);
    if (!response.ok) throw new Error(`Map asset ${response.status}`);
    return response.json();
  }

  /** Load the fixed GeoJSON assets, cache layer SVG markup and return source metadata. */
  async function load() {
    const [fields, pipelines, sources] = await Promise.all([
      read('fields.geojson'),
      read('pipelines.geojson'),
      read('sources.json'),
    ]);
    if (!Array.isArray(fields.features) || !Array.isArray(pipelines.features))
      throw new Error('Invalid map snapshot');
    const areas = [],
      points = [];
    fields.features.forEach((feature) => {
      const geometry = feature.geometry;
      if (geometry.type === 'Point') points.push(pointPath(geometry.coordinates));
      else if (geometry.type === 'MultiPoint')
        geometry.coordinates.forEach((c) => points.push(pointPath(c)));
      else areas.push(geometryPath(geometry));
    });
    // Batch background shapes into three paths, keeping zoom and country clicks light.
    markup.fields =
      `<path class="map-field-area" fill-rule="nonzero" d="${areas.join('')}` +
      `"/><path class="map-field-point" d="${points.join('')}"/>`;
    markup.pipelines =
      '<path class="map-pipeline" d="' +
      `${pipelines.features.map((f) => geometryPath(f.geometry)).join('')}"/>`;
    return sources;
  }

  return { load, markup: (kind) => markup[kind] };
})();
