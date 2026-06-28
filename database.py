
# pyrefly: ignore [missing-import]
import bcrypt
from datetime import date, time, timedelta
from models import db, Clinic, Doctor, Patient, Appointment, AvailableSlot


def init_db(app):
    with app.app_context():
        db.create_all()
        _seed_data()


def _seed_data():
    # Evitar duplicados
    if Clinic.query.first():
        return

    # ─── Sucursal única ─────────────────────────────────────────────────────
    clinica = Clinic(
        nombre="Clínica CRUZ DENT",
        direccion="C.1 MZ C, LT 10 VILLA ELBA, SJM, Lima",
        telefono="940 168 549",
        horario="Lun–Vie: 8:00 am – 7:00 pm  |  Sáb: 8:00 am – 1:00 pm",
        email="contacto@cruzdent.pe",
    )
    db.session.add(clinica)
    db.session.flush()

    # ─── Doctores ────────────────────────────────────────────────────────────
    doctores = [
        Doctor(nombre="Dr. Carlos Mendoza", especialidad="Odontología General", clinic_id=clinica.id),
        Doctor(nombre="Dra. Lucía Ramírez", especialidad="Ortodoncia", clinic_id=clinica.id),
        Doctor(nombre="Dr. Andrés Torres", especialidad="Endodoncia", clinic_id=clinica.id),
    ]
    for d in doctores:
        db.session.add(d)
    db.session.flush()

    # ─── Slots disponibles (próximos 14 días hábiles) ───────────────────────
    horas_manana = [time(9, 0), time(10, 0), time(11, 0), time(12, 0)]
    horas_tarde = [time(14, 0), time(15, 0), time(16, 0), time(17, 0)]
    horas_disponibles = horas_manana + horas_tarde

    hoy = date.today()
    dias_generados = 0
    dia_actual = hoy + timedelta(days=1)

    while dias_generados < 14:
        if dia_actual.weekday() < 5:  # Lun–Vie
            for doc in doctores:
                for h in horas_disponibles:
                    slot = AvailableSlot(
                        doctor_id=doc.id,
                        fecha=dia_actual,
                        hora=h,
                        disponible=True,
                    )
                    db.session.add(slot)
            dias_generados += 1
        dia_actual += timedelta(days=1)

    # ─── Pacientes de prueba ─────────────────────────────────────────────────
    def make_hash(pw: str) -> str:
        return bcrypt.hashpw(pw.encode(), bcrypt.gensalt()).decode()

    p1 = Patient(
        dni="12345678",
        nombre="Juan",
        apellido="Pérez",
        correo="paciente@demo.com",
        celular="987654321",
        direccion="Calle Los Pinos 140, chorrillos",
        password_hash=make_hash("dental123"),
    )
    p2 = Patient(
        dni="87654321",
        nombre="María",
        apellido="García",
        correo="maria@demo.com",
        celular="912345678",
        direccion="Jr. Las begonias 180, SJM",
        password_hash=make_hash("dental123"),
    )
    db.session.add_all([p1, p2])
    db.session.flush()

    # ─── Citas de prueba ─────────────────────────────────────────────────────
    # Buscar slots disponibles y asignar
    slot1 = AvailableSlot.query.filter_by(
        doctor_id=doctores[0].id, disponible=True
    ).order_by(AvailableSlot.fecha, AvailableSlot.hora).first()

    slot2 = AvailableSlot.query.filter_by(
        doctor_id=doctores[1].id, disponible=True
    ).order_by(AvailableSlot.fecha, AvailableSlot.hora).first()

    if slot1:
        cita1 = Appointment(
            patient_id=p1.id,
            doctor_id=doctores[0].id,
            fecha=slot1.fecha,
            hora=slot1.hora,
            estado="programada",
        )
        slot1.disponible = False
        db.session.add(cita1)

    if slot2:
        cita2 = Appointment(
            patient_id=p1.id,
            doctor_id=doctores[1].id,
            fecha=slot2.fecha,
            hora=slot2.hora,
            estado="programada",
        )
        slot2.disponible = False
        db.session.add(cita2)

    db.session.commit()
    print("[OK] Base de datos inicializada con datos de prueba.")
