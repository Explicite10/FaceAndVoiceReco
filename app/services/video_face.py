import cv2
import numpy as np

from app.services.antispoof import real_probability
from app.services.face_engine import Face, de_frente, detect_faces, personas, pick_best_face, pose
from app.services.image_quality import sharpness
from app.services.orientacion import girar, orientacion

# Los candidatos se guardan reducidos para acotar memoria; SFace trabaja a 112 px.
_MAX_STORED_SIDE = 256


def elegir_cara(inside: list[tuple]) -> tuple:
    """La cara de un tramo para comparar con la INE: la mas nitida de las que estan de frente.

    El video incluye los gestos del reto (girar, tapar con la mano): la mas nitida
    a secas solia salir de lado y bajaba la similitud contra la INE, que es de frente.
    Si en el tramo nunca miro de frente, la menos girada.
    """
    frente = [c for c in inside if c[3]["frontal"]]
    if frente:
        return max(frente, key=lambda c: c[1])
    return min(inside, key=lambda c: (c[3]["giro"], -c[1]))


def best_faces_by_segment(
    video_path: str,
    segments: int = 3,
    frame_step: int = 5,
    max_frames: int = 300,
    min_face_area: int = 60 * 60,
    padding_ratio: float = 0.30,
    ventana: tuple[float, float | None] | None = None,
) -> tuple[list[dict | None], dict]:
    """Divide el video en tramos de igual duracion y devuelve la cara mas nitida de cada uno.

    Cada elemento es {"crop", "face", "time_sec", "live_score"} o None si en ese
    tramo no hubo cara. `live_score` promedia el detector de suplantacion sobre
    todos los cuadros con cara del tramo, no solo el elegido: es mas estable.
    `face` viene en coordenadas del recorte, lista para embed() sin volver a detectar.
    Los tramos se calculan con los cuadros realmente leidos: los .webm de Chrome
    suelen no traer la duracion en los metadatos.

    Tambien devuelve cuantas caras hubo por cuadro, para detectar a otra persona
    en el video (solo se usa la mas grande para comparar).

    Con `ventana` (segundos en que se leyo la frase) los tramos son por tiempo:
    los primeros `segments - 1` reparten lo que hay antes de la frase (los gestos)
    y el ultimo es la frase. Cada tramo lleva "role": "gestos" o "frase".
    """
    # Si el celular grabo la imagen acostada (sin etiqueta de rotacion), se endereza.
    angulo = orientacion(video_path)
    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        return [None] * segments, {"max_faces_in_frame": 0, "multi_face_frames": 0, "first_multi_face_sec": None}

    candidates: list[tuple[int, float, float, dict]] = []
    video_px = None
    frame_index = 0
    processed = 0
    max_faces = 0
    multi_face_frames = 0
    first_multi_face_sec = None

    try:
        while True:
            ok, frame_bgr = cap.read()
            if not ok:
                break

            frame_index += 1
            if frame_index % frame_step != 0:
                continue

            processed += 1
            if processed > max_frames:
                break

            time_sec = cap.get(cv2.CAP_PROP_POS_MSEC) / 1000.0
            frame_bgr = girar(frame_bgr, angulo)
            frame_rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
            faces = detect_faces(frame_rgb)
            n_personas = personas(faces)
            max_faces = max(max_faces, n_personas)
            if n_personas > 1:
                multi_face_frames += 1
                if first_multi_face_sec is None:
                    first_multi_face_sec = round(time_sec, 2)

            face = pick_best_face(faces)
            if face is None:
                continue

            h_img, w_img = frame_rgb.shape[:2]
            x1, y1, x2, y2 = [int(v) for v in face.bbox]
            pad_x = int(max(0, x2 - x1) * padding_ratio)
            pad_y = int(max(0, y2 - y1) * padding_ratio)
            cx1, cy1 = max(0, x1 - pad_x), max(0, y1 - pad_y)
            cx2, cy2 = min(w_img, x2 + pad_x), min(h_img, y2 + pad_y)

            if (cx2 - cx1) * (cy2 - cy1) < min_face_area:
                continue

            face_gray = cv2.cvtColor(
                frame_bgr[max(0, y1):max(0, y2), max(0, x1):max(0, x2)], cv2.COLOR_BGR2GRAY
            )
            if face_gray.size == 0:
                continue
            nitidez = sharpness(face_gray)
            quality = face.score * nitidez
            live = real_probability(frame_bgr, face.bbox)

            crop = frame_rgb[cy1:cy2, cx1:cx2]
            row = face.row.copy()
            # Fila YuNet: x, y, w, h y luego 5 puntos (x, y). w y h no se desplazan.
            row[0] -= cx1
            row[1] -= cy1
            row[4:14:2] -= cx1
            row[5:14:2] -= cy1

            scale = min(1.0, _MAX_STORED_SIDE / max(crop.shape[:2]))
            if scale < 1.0:
                crop = cv2.resize(
                    crop,
                    (max(1, round(crop.shape[1] * scale)), max(1, round(crop.shape[0] * scale))),
                    interpolation=cv2.INTER_AREA,
                )
                row[:14] *= scale
            else:
                crop = crop.copy()

            local = Face(
                bbox=np.array([row[0], row[1], row[0] + row[2], row[1] + row[3]], dtype=np.float32),
                score=face.score,
                row=row,
            )
            candidates.append((frame_index, quality, live, {"crop": crop, "face": local, "time_sec": round(time_sec, 2),
                                                            "frontal": de_frente(face.row), "giro": pose(face.row)[0],
                                                            # Solo informativo: que tan grande y nitida se vio la cara.
                                                            "cara_px": int(min(x2 - x1, y2 - y1)),
                                                            "nitidez": round(nitidez, 2)}))
            video_px = f"{w_img} x {h_img}"
    finally:
        cap.release()

    total = frame_index
    if ventana:
        inicio, fin = ventana
        fin = fin if fin is not None else float("inf")
        n_gestos = segments - 1
        tramos = [
            ("gestos", [c for c in candidates if inicio * k / n_gestos <= c[3]["time_sec"] < inicio * (k + 1) / n_gestos])
            for k in range(n_gestos)
        ] + [("frase", [c for c in candidates if inicio <= c[3]["time_sec"] <= fin])]
    else:
        tramos = [
            (None, [c for c in candidates if total * k / segments < c[0] <= total * (k + 1) / segments])
            for k in range(segments)
        ]

    result: list[dict | None] = []
    for role, inside in tramos:
        if not inside:
            result.append(None)
            continue
        best = dict(elegir_cara(inside)[3])
        best["live_score"] = round(float(np.mean([c[2] for c in inside])), 4)
        best["role"] = role
        result.append(best)

    stats = {
        "max_faces_in_frame": max_faces,
        "multi_face_frames": multi_face_frames,
        "first_multi_face_sec": first_multi_face_sec,
        "video_px": video_px,
    }
    return result, stats
