import * as THREE from "three";
import { RoomEnvironment } from
  "three/addons/environments/RoomEnvironment.js";

import gsap from "gsap";
import { ScrollTrigger } from "gsap/ScrollTrigger";
import Lenis from "lenis";

import "./style.css";

gsap.registerPlugin(ScrollTrigger);

const reduced = window.matchMedia(
  "(prefers-reduced-motion: reduce)"
).matches;



const engines = [
  {
    title: "Understand the source.",
    description:
      "Inspect repository structure and source evidence. " +
      "Lexical and semantic indexes support " +
      "contextual engineering investigations."
  },
  {
    title: "Reason with evidence.",
    description:
      "Local AI analyzes retrieved source excerpts " +
      "and returns evidence-cited findings. " +
      "AI output remains advisory."
  },
  {
    title: "Inspect the exposure.",
    description:
      "Specialized security engines inspect " +
      "dependencies, credentials and source patterns. " +
      "Incomplete assessments must not imply security."
  },
  {
    title: "Validate the software.",
    description:
      "Controlled workflows combine repository " +
      "inspection, security evidence and isolated " +
      "software validation."
  },
  {
    title: "Establish release confidence.",
    description:
      "Release records bind engineering evidence " +
      "to artifacts and review decisions. " +
      "Review does not automatically authorize deployment."
  }
];

function selectEngine(index) {
  const engine = engines[index];

  document.querySelectorAll("[data-engine]")
    .forEach((button, i) => {
      button.classList.toggle("active", i === index);
      button.setAttribute(
        "aria-pressed", String(i === index)
      );
    });

  document.querySelector("#engine-index").textContent =
    `ENGINE / 0${index + 1}`;

  document.querySelector("#engine-title").textContent =
    engine.title;

  document.querySelector("#engine-description").textContent =
    engine.description;

  if (!reduced) {
    gsap.fromTo(
      ".engine-copy",
      { opacity: 0, y: 8 },
      { opacity: 1, y: 0, duration: .4 }
    );
  }
}

document.querySelectorAll("[data-engine]")
  .forEach(button => {
    button.addEventListener("click", () => {
      selectEngine(Number(button.dataset.engine));
    });
  });

selectEngine(0);

if (!reduced) {
  const lenis = new Lenis({
    duration: 1.1,
    smoothWheel: true
  });

  lenis.on("scroll", ScrollTrigger.update);

  gsap.ticker.add(time => lenis.raf(time * 1000));

  gsap.from(".reveal", {
    opacity: 0,
    y: 24,
    stagger: .12,
    duration: 1.15,
    ease: "power3.out"
  });

  document.querySelectorAll(".section-heading")
    .forEach(element => {
      gsap.from(element, {
        scrollTrigger: {
          trigger: element,
          start: "top 90%",
          once: true
        },
        opacity: 0,
        y: 35,
        duration: .9
      });
    });
}

function initializeScene() {
  const container = document.querySelector("#scene");
  const status = document.querySelector("#renderer-label");

  let renderer;

  try {
    renderer = new THREE.WebGLRenderer({
      antialias: true,
      alpha: true,
      powerPreference: "low-power"
    });
  } catch {
    status.textContent = "STATIC RENDERING MODE";
    return;
  }

  try {
    renderer.setPixelRatio(
      Math.min(window.devicePixelRatio, 1.5)
    );

    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.toneMappingExposure = 1.25;
    renderer.outputColorSpace = THREE.SRGBColorSpace;

    container.appendChild(renderer.domElement);

    const scene = new THREE.Scene();

    const camera = new THREE.PerspectiveCamera(
      38, 1, .1, 100
    );

    camera.position.set(0, 0, 8.5);

    const pmrem = new THREE.PMREMGenerator(renderer);
    const room = new RoomEnvironment();
    const environment = pmrem.fromScene(room, .04);

    scene.environment = environment.texture;

    room.dispose();
    pmrem.dispose();

    const sculpture = new THREE.Group();
    scene.add(sculpture);

    const geometry = new THREE.TorusKnotGeometry(
      1.45, .36, 420, 56, 2, 3
    );

    const positions = geometry.attributes.position;

    for (let i = 0; i < positions.count; i++) {
      const x = positions.getX(i);
      const y = positions.getY(i);
      const z = positions.getZ(i);

      const deformation =
        1 + .035 * Math.sin(x * 8 + z * 4) *
        Math.cos(y * 5);

      positions.setXYZ(
        i,
        x * deformation,
        y * deformation,
        z * deformation
      );
    }

    geometry.computeVertexNormals();

    const metal = new THREE.MeshPhysicalMaterial({
      color: 0x9699a8,
      metalness: .97,
      roughness: .22,
      clearcoat: .6,
      clearcoatRoughness: .12,
      envMapIntensity: 1.4
    });

    const mesh = new THREE.Mesh(geometry, metal);

    sculpture.add(mesh);

    const edgeGeometry =
      new THREE.TorusGeometry(
        2.35, .009, 6, 220
      );

    const edgeMaterial =
      new THREE.MeshBasicMaterial({
        color: 0x7b7a91,
        transparent: true,
        opacity: .33
      });

    for (let i = 0; i < 3; i++) {
      const ring = new THREE.Mesh(
        edgeGeometry, edgeMaterial
      );

      ring.rotation.set(
        .7 + i * .65,
        .4 + i * .35,
        .2
      );

      sculpture.add(ring);
    }

    const particleGeometry =
      new THREE.BufferGeometry();

    const particlePositions =
      new Float32Array(1800 * 3);

    for (let i = 0; i < 1800; i++) {
      const phi = Math.random() * Math.PI * 2;
      const theta = Math.acos(Math.random() * 2 - 1);
      const r = 2.3 + Math.random() * .8;

      particlePositions[i * 3] =
        r * Math.sin(theta) * Math.cos(phi);

      particlePositions[i * 3 + 1] =
        r * Math.sin(theta) * Math.sin(phi);

      particlePositions[i * 3 + 2] =
        r * Math.cos(theta);
    }

    particleGeometry.setAttribute(
      "position",
      new THREE.BufferAttribute(particlePositions, 3)
    );

    const particles = new THREE.Points(
      particleGeometry,
      new THREE.ShaderMaterial({
        transparent: true,
        depthWrite: false,

        uniforms: {
          time: { value: 0 },
          color: {
            value: new THREE.Color("#a5a3c4")
          }
        },

        vertexShader: `
          uniform float time;
          varying float intensity;

          void main() {
            vec3 p = position;

            p += normalize(p) *
              sin(time * 0.35 + position.x * 4.0) *
              0.035;

            vec4 mv = modelViewMatrix *
              vec4(p, 1.0);

            intensity =
              0.35 + 0.65 *
              sin(position.z * 4.0 + time) *
              sin(position.z * 4.0 + time);

            gl_PointSize =
              clamp(8.0 / -mv.z, 0.8, 2.5);

            gl_Position =
              projectionMatrix * mv;
          }
        `,

        fragmentShader: `
          uniform vec3 color;
          varying float intensity;

          void main() {
            float d = length(
              gl_PointCoord - vec2(0.5)
            );

            float alpha =
              1.0 - smoothstep(0.08, 0.5, d);

            gl_FragColor = vec4(
              color, alpha * intensity * 0.7
            );
          }
        `
      })
    );

    sculpture.add(particles);

    const light = new THREE.DirectionalLight(
      0xe4e5ff, 3.8
    );

    light.position.set(3, 5, 4);
    scene.add(light);

    const rim = new THREE.DirectionalLight(
      0xa9b0d8, 2.3
    );

    rim.position.set(-4, -2, -3);
    scene.add(rim);

    let mx = 0;
    let my = 0;
    let visible = true;

    function resize() {
      const width = container.clientWidth;
      const height = container.clientHeight;

      if (!width || !height) return;

      camera.aspect = width / height;
      camera.updateProjectionMatrix();

      renderer.setSize(width, height);

      sculpture.scale.setScalar(
        width < 650 ? .78 : 1
      );

      renderer.render(scene, camera);
    }

    const resizeObserver =
      new ResizeObserver(resize);

    resizeObserver.observe(container);

    window.addEventListener("pointermove", event => {
      if (reduced) return;

      mx = (event.clientX / innerWidth - .5);
      my = (event.clientY / innerHeight - .5);
    }, { passive: true });

    const visibilityObserver =
      new IntersectionObserver(entries => {
        visible = entries[0].isIntersecting;
      });

    visibilityObserver.observe(container);

    sculpture.rotation.set(.45, -.35, .15);

    resize();

    container.classList.add("webgl-ready");

    status.textContent = "WEBGL 2 / PROCEDURAL GEOMETRY";

    if (!reduced) {
      let lastFrame = 0;

      renderer.setAnimationLoop(ms => {
        if (
          !visible ||
          document.hidden ||
          ms - lastFrame < 1000 / 30
        ) return;

        lastFrame = ms;

        const t = ms * .001;

        sculpture.rotation.x +=
          (.45 + my * .3 -
          sculpture.rotation.x) * .035;

        sculpture.rotation.y =
          t * .09 + mx * .25;

        sculpture.rotation.z =
          Math.sin(t * .2) * .12;

        particles.material.uniforms.time.value = t;

        renderer.render(scene, camera);
      });
    }

    renderer.domElement.addEventListener(
      "webglcontextlost",
      event => {
        event.preventDefault();
        renderer.setAnimationLoop(null);
        container.classList.remove("webgl-ready");
        status.textContent = "STATIC RENDERING MODE";
      }
    );

    window.addEventListener("pagehide", () => {
      renderer.setAnimationLoop(null);
      resizeObserver.disconnect();
      visibilityObserver.disconnect();
      geometry.dispose();
      metal.dispose();
      edgeGeometry.dispose();
      edgeMaterial.dispose();
      particleGeometry.dispose();
      particles.material.dispose();
      environment.dispose();
      renderer.dispose();
    }, { once: true });

  } catch (error) {
    renderer.setAnimationLoop(null);
    renderer.dispose();
    renderer.domElement.remove();

    container.classList.remove("webgl-ready");
    status.textContent = "STATIC RENDERING MODE";

    console.warn("3D rendering unavailable:", error);
  }
}

initializeScene();
