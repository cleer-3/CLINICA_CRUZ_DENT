"""
firebase_service.py — Sincronización con Firebase Firestore
Si el archivo serviceAccountKey.json no existe o hay error, el sistema funciona
en modo degradado (solo SQLite, sin Firebase).
"""
import os
from datetime import datetime

_firebase_ok = False
_db = None


def init_firebase():
    global _firebase_ok, _db
    cred_path = os.getenv('FIREBASE_CREDENTIALS_PATH', 'serviceAccountKey.json')
    if not os.path.exists(cred_path):
        print(f"[Firebase] Archivo de credenciales no encontrado: {cred_path} — modo degradado.")
        return

    try:
        # pyrefly: ignore [missing-import]
        import firebase_admin
        # pyrefly: ignore [missing-import]
        from firebase_admin import credentials, firestore

        if not firebase_admin._apps:
            cred = credentials.Certificate(cred_path)
            firebase_admin.initialize_app(cred)

        _db = firestore.client()
        _firebase_ok = True
        print("[Firebase] Conexion exitosa con Firestore.")
    except Exception as e:
        print(f"[Firebase] Error al inicializar: {e} — modo degradado.")


def is_connected():
    return _firebase_ok


def sync_appointment(appointment, patient, doctor, clinic):
    """Crea o actualiza un documento de cita en Firestore."""
    if not _firebase_ok:
        return False
    try:
        doc_ref = _db.collection('appointments').document(str(appointment.id))
        doc_ref.set({
            'appointment_id':   appointment.id,
            'patient_dni':      patient.dni,
            'patient_nombre':   f"{patient.nombre} {patient.apellido}",
            'patient_correo':   patient.correo,
            'patient_celular':  patient.celular or '',
            'doctor_nombre':    doctor.nombre,
            'especialidad':     doctor.especialidad,
            'fecha':            appointment.fecha.strftime('%Y-%m-%d'),
            'hora':             appointment.hora.strftime('%H:%M'),
            'estado':           appointment.estado,
            'clinic_nombre':    clinic.nombre if clinic else '',
            'clinic_direccion': clinic.direccion if clinic else '',
            'created_at':       appointment.created_at.isoformat() if appointment.created_at else '',
            'updated_at':       datetime.utcnow().isoformat(),
        }, merge=True)
        return True
    except Exception as e:
        print(f"[Firebase] Error al sincronizar cita {appointment.id}: {e}")
        return False


def sync_all_appointments(appointments_data):
    """Re-sincroniza todas las citas con Firestore (batch)."""
    if not _firebase_ok:
        return 0, "Firebase no está conectado."
    try:
        batch = _db.batch()
        count = 0
        for item in appointments_data:
            ref = _db.collection('appointments').document(str(item['appointment_id']))
            batch.set(ref, item, merge=True)
            count += 1
            if count % 400 == 0:       # Firestore límite 500 por batch
                batch.commit()
                batch = _db.batch()
        batch.commit()
        return count, None
    except Exception as e:
        return 0, str(e)


def delete_appointment(appointment_id):
    """Elimina un documento de cita de Firestore."""
    if not _firebase_ok:
        return False
    try:
        _db.collection('appointments').document(str(appointment_id)).delete()
        return True
    except Exception as e:
        print(f"[Firebase] Error al eliminar cita {appointment_id}: {e}")
        return False


def get_firestore_appointments():
    """Obtiene todas las citas desde Firestore."""
    if not _firebase_ok:
        return []
    try:
        docs = _db.collection('appointments').stream()
        return [doc.to_dict() for doc in docs]
    except Exception as e:
        print(f"[Firebase] Error al leer citas: {e}")
        return []
