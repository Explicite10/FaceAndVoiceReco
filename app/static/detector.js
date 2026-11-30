// Worker del detector: MediaPipe corre aqui y no en la pagina, asi la vista
// previa de la camara no se traba en equipos lentos. La pagina manda un cuadro
// a la vez (ImageBitmap) y espera la respuesta antes de mandar el siguiente.
//
// Es un Worker clasico (no "module") a proposito: MediaPipe carga su WASM con
// importScripts, que no existe en los Workers de modulo. El codigo comun se
// trae con import() dinamico, que si funciona aqui.

let core = null, tareas = null;
// Errores seguidos al analizar. En algunos Android la GPU deja de responder al
// empezar la grabacion y cada cuadro falla: entonces se recarga en CPU (una vez).
let fallos = 0, enCpu = false, recargando = false;
const FALLOS_PARA_CPU = 5;

async function pasarACpu() {
  recargando = true;
  try {
    const nuevas = await core.cargar(true);
    core.cerrar(tareas);
    tareas = nuevas;
    enCpu = true;
  } catch { /* se queda como estaba; la pagina avanza por tiempo */ }
  fallos = 0;
  recargando = false;
}

self.onmessage = async (e) => {
  const m = e.data;
  if (m.tipo === "init") {
    try {
      core = await import("./detector-core.js");
      tareas = await core.cargar();
      self.postMessage({ tipo: "listo", ok: true });
    } catch (err) {
      self.postMessage({ tipo: "listo", ok: false, error: String(err) });
    }
  } else if (m.tipo === "cuadro") {
    let res = null;
    if (!recargando) {
      try {
        res = core.analizar(tareas, m.bitmap, m.t, m.manos);
        fallos = 0;
      } catch { fallos += 1; /* un cuadro fallido no detiene nada */ }
    }
    m.bitmap.close();
    self.postMessage({ tipo: "res", id: m.id, ...res });
    if (fallos >= FALLOS_PARA_CPU && !enCpu && !recargando) pasarACpu();
  }
};
