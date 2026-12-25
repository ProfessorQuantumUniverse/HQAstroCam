# HQAstroCam website

Plain HTML, CSS and JavaScript modules, no build step. To see it locally, run `python -m http.server` here.

- `index.html`: start page. Each `<section data-step>` is one chapter; `KEYS` in `js/scene.js` holds one pose per chapter.
- `js/scene.js`: Moon, stars, frames and screens. `js/camera-model.js`: the HQ Camera.
- `docs/`: the guides.

## Sources

- `img/moon-*.webp`, `img/relief-*.webp`: [CGI Moon Kit](https://svs.gsfc.nasa.gov/4720), NASA's Scientific Visualization Studio. The relief holds the slope to the east (red) and north (green), ±0.6.
- `img/photo-*.webp`, `img/copernicus.webp`: Moon photo © Lorenzo Bay-Müller, turned so that north is up.
- `img/stars.bin`: 5,044 stars from [d3-celestial](https://github.com/ofrohn/d3-celestial) (BSD licence). Five 16-bit integers per star: x, y, z, magnitude and colour index × 1000.
- `js/vendor`: [three.js](https://threejs.org) 0.185.1 (MIT). `fonts`: Archivo (OFL).
