import os
import csv
import io
# pyrefly: ignore [missing-import]
from flask import (Flask, render_template, request, redirect, url_for,
                   flash, jsonify, session, make_response)
# pyrefly: ignore [missing-import]
from flask_login import LoginManager, login_user, logout_user, login_required, current_user
# pyrefly: ignore [missing-import]
from flask_mail import Mail, Message
# pyrefly: ignore [missing-import]
import bcrypt
from datetime import date, datetime
from functools import wraps
# pyrefly: ignore [missing-import]
from dotenv import load_dotenv
# pyrefly: ignore [missing-import]
from models import db, Patient, Doctor, Appointment, AvailableSlot, Clinic
# pyrefly: ignore [missing-import]
from database import init_db
import firebase_service

load_dotenv()

app = Flask(__name__)

# ─── Configuración ─────────────────────────────────────────────────────────────
app.config['SECRET_KEY'] = os.getenv('SECRET_KEY', 'dev-secret-key-2024')
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///dental.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

# Flask-Mail (Gmail SMTP)
app.config['MAIL_SERVER'] = 'smtp.gmail.com'
app.config['MAIL_PORT'] = 587
app.config['MAIL_USE_TLS'] = True
app.config['MAIL_USERNAME'] = os.getenv('MAIL_USERNAME', '')
app.config['MAIL_PASSWORD'] = os.getenv('MAIL_PASSWORD', '')
app.config['MAIL_DEFAULT_SENDER'] = os.getenv('MAIL_USERNAME', 'noreply@cruzdent.pe')

# Credenciales admin
ADMIN_USERNAME = os.getenv('ADMIN_USERNAME', 'admin')
ADMIN_PASSWORD = os.getenv('ADMIN_PASSWORD', 'admin2024')
ADMIN_DELETE_PASSWORD = os.getenv('ADMIN_DELETE_PASSWORD', 'eliminar2024')

db.init_app(app)
mail = Mail(app)

login_manager = LoginManager(app)
login_manager.login_view = 'login'
login_manager.login_message = 'Por favor inicia sesion para continuar.'
login_manager.login_message_category = 'info'


@login_manager.user_loader
def load_user(user_id):
    return Patient.query.get(int(user_id))


# ─── Decorador: admin requerido ────────────────────────────────────────────────
def admin_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not session.get('is_admin'):
            flash('Acceso restringido al administrador.', 'error')
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated


# ─── Context processor: firebase_ok disponible en templates admin ──────────────
@app.context_processor
def inject_firebase_status():
    return {'firebase_ok': firebase_service.is_connected()}


# ─── Helper: enviar correo ─────────────────────────────────────────────────────
def send_email(subject: str, recipient: str, html_body: str):
    try:
        username = app.config.get('MAIL_USERNAME', '')
        password = app.config.get('MAIL_PASSWORD', '')
        if not username or not password:
            print(f"[EMAIL ERROR] SMTP no configurado. MAIL_USERNAME='{username}', MAIL_PASSWORD={'(vacio)' if not password else '(configurado)'}")
            return
        print(f"[EMAIL] Enviando correo a {recipient}...")
        print(f"[EMAIL] Desde: {username} | Servidor: {app.config.get('MAIL_SERVER')}:{app.config.get('MAIL_PORT')}")
        msg = Message(subject=subject, recipients=[recipient], html=html_body)
        mail.send(msg)
        print(f"[EMAIL OK] Correo enviado exitosamente a {recipient}")
    except Exception as e:
        print(f"[EMAIL ERROR] No se pudo enviar correo a {recipient}")
        print(f"[EMAIL ERROR] Asunto: {subject}")
        print(f"[EMAIL ERROR] Detalle: {type(e).__name__}: {e}")


def email_cita_confirmada(patient: Patient, appointment: Appointment):
    clinic = Clinic.query.first()
    doctor = appointment.doctor
    fecha_str = appointment.fecha.strftime("%A %d de %B, %Y").capitalize()
    hora_str = appointment.hora.strftime("%I:%M %p")
    html = render_template('email_confirmacion.html', patient=patient,
                           appointment=appointment, doctor=doctor,
                           clinic=clinic, fecha_str=fecha_str, hora_str=hora_str)
    send_email("Cita confirmada - Clinica Dental Sonrisa", patient.correo, html)


def email_cita_cancelada(patient: Patient, appointment: Appointment):
    clinic = Clinic.query.first()
    doctor = appointment.doctor
    fecha_str = appointment.fecha.strftime("%A %d de %B, %Y").capitalize()
    hora_str = appointment.hora.strftime("%I:%M %p")
    html = render_template('email_cancelacion.html', patient=patient,
                           appointment=appointment, doctor=doctor,
                           clinic=clinic, fecha_str=fecha_str, hora_str=hora_str)
    send_email("Cita cancelada - Clinica Dental Sonrisa", patient.correo, html)


# ─── Helper: sincronizar cita con Firebase ─────────────────────────────────────
def _sync_to_firebase(appointment):
    clinic = Clinic.query.first()
    firebase_service.sync_appointment(
        appointment, appointment.patient, appointment.doctor, clinic
    )


# ─── Rutas: autenticacion ──────────────────────────────────────────────────────
@app.route('/')
def index():
    if session.get('is_admin'):
        return redirect(url_for('admin_dashboard'))
    if current_user.is_authenticated:
        return redirect(url_for('dashboard'))
    return redirect(url_for('login'))


@app.route('/login', methods=['GET', 'POST'])
def login():
    if session.get('is_admin'):
        return redirect(url_for('admin_dashboard'))
    if current_user.is_authenticated:
        return redirect(url_for('dashboard'))

    if request.method == 'POST':
        identifier = request.form.get('identifier', '').strip()
        password   = request.form.get('password', '').strip()

        # ── Verificar si es admin ──────────────────────────────────────────────
        if identifier == ADMIN_USERNAME and password == ADMIN_PASSWORD:
            session['is_admin'] = True
            session.permanent = True
            return redirect(url_for('admin_dashboard'))

        # ── Verificar si es paciente ───────────────────────────────────────────
        patient = Patient.query.filter(
            (Patient.dni == identifier) | (Patient.correo == identifier)
        ).first()

        if patient and bcrypt.checkpw(password.encode(), patient.password_hash.encode()):
            login_user(patient)
            next_page = request.args.get('next')
            return redirect(next_page or url_for('dashboard'))
        else:
            flash('Usuario/DNI o contrasena incorrectos.', 'error')

    return render_template('login.html')


@app.route('/logout')
def logout():
    if session.get('is_admin'):
        session.pop('is_admin', None)
        flash('Sesion de administrador cerrada.', 'success')
        return redirect(url_for('login'))
    logout_user()
    flash('Sesion cerrada correctamente.', 'success')
    return redirect(url_for('login'))


# ─── Rutas: panel del paciente ─────────────────────────────────────────────────
@app.route('/dashboard')
@login_required
def dashboard():
    citas_proximas = Appointment.query.filter_by(
        patient_id=current_user.id, estado='programada'
    ).order_by(Appointment.fecha, Appointment.hora).limit(3).all()
    total_programadas = Appointment.query.filter_by(
        patient_id=current_user.id, estado='programada'
    ).count()
    clinic = Clinic.query.first()
    return render_template('dashboard.html', citas=citas_proximas,
                           total=total_programadas, clinic=clinic, today=date.today())


@app.route('/appointments')
@login_required
def appointments():
    estado = request.args.get('estado', 'programada')
    citas = Appointment.query.filter_by(
        patient_id=current_user.id, estado=estado
    ).order_by(Appointment.fecha.desc(), Appointment.hora.desc()).all()
    return render_template('appointments.html', citas=citas,
                           estado_filtro=estado, today=date.today())


@app.route('/appointments/<int:cita_id>')
@login_required
def appointment_detail(cita_id):
    cita = Appointment.query.filter_by(
        id=cita_id, patient_id=current_user.id).first_or_404()
    clinic = Clinic.query.first()
    return render_template('appointment_detail.html', cita=cita,
                           clinic=clinic, today=date.today())


@app.route('/appointments/<int:cita_id>/cancel', methods=['POST'])
@login_required
def cancel_appointment(cita_id):
    cita = Appointment.query.filter_by(
        id=cita_id, patient_id=current_user.id).first_or_404()
    if cita.estado != 'programada':
        flash('Esta cita no puede cancelarse.', 'error')
        return redirect(url_for('appointments'))
    slot = AvailableSlot.query.filter_by(
        doctor_id=cita.doctor_id, fecha=cita.fecha, hora=cita.hora).first()
    if slot:
        slot.disponible = True
    cita.estado = 'cancelada'
    db.session.commit()
    _sync_to_firebase(cita)
    email_cita_cancelada(current_user, cita)
    flash('Cita cancelada. Te enviamos un correo de confirmacion.', 'success')
    return redirect(url_for('appointments'))


@app.route('/appointments/<int:cita_id>/reschedule', methods=['GET', 'POST'])
@login_required
def reschedule_appointment(cita_id):
    cita = Appointment.query.filter_by(
        id=cita_id, patient_id=current_user.id).first_or_404()
    if cita.estado != 'programada':
        flash('Solo puedes reagendar citas programadas.', 'error')
        return redirect(url_for('appointments'))
    doctors = Doctor.query.all()
    if request.method == 'POST':
        doctor_id = request.form.get('doctor_id', type=int)
        slot_id   = request.form.get('slot_id', type=int)
        new_slot = AvailableSlot.query.filter_by(
            id=slot_id, doctor_id=doctor_id, disponible=True).first()
        if not new_slot:
            flash('El horario ya no esta disponible. Elige otro.', 'error')
            return redirect(url_for('reschedule_appointment', cita_id=cita_id))
        old_slot = AvailableSlot.query.filter_by(
            doctor_id=cita.doctor_id, fecha=cita.fecha, hora=cita.hora).first()
        if old_slot:
            old_slot.disponible = True
        cita.doctor_id = doctor_id
        cita.fecha = new_slot.fecha
        cita.hora  = new_slot.hora
        new_slot.disponible = False
        db.session.commit()
        _sync_to_firebase(cita)
        email_cita_confirmada(current_user, cita)
        flash('Cita reagendada. Te enviamos un correo con los detalles.', 'success')
        return redirect(url_for('appointment_detail', cita_id=cita_id))
    return render_template('reschedule.html', cita=cita, doctors=doctors)


@app.route('/api/slots')
def api_slots():
    # Accesible tanto para pacientes (Flask-Login) como para admin (session)
    if not current_user.is_authenticated and not session.get('is_admin'):
        return jsonify({'error': 'No autorizado'}), 401

    doctor_id = request.args.get('doctor_id', type=int)
    if not doctor_id:
        return jsonify([])
    slots = AvailableSlot.query.filter_by(
        doctor_id=doctor_id, disponible=True
    ).filter(AvailableSlot.fecha >= date.today()).order_by(
        AvailableSlot.fecha, AvailableSlot.hora).all()
    result = {}
    for s in slots:
        fecha_str = s.fecha.strftime('%Y-%m-%d')
        if fecha_str not in result:
            result[fecha_str] = {
                'fecha_str': fecha_str,
                'fecha_display': s.fecha.strftime('%d/%m/%Y'),
                'dia_semana': _dia_semana(s.fecha.weekday()),
                'horas': []
            }
        result[fecha_str]['horas'].append({
            'slot_id': s.id,
            'hora': s.hora.strftime('%H:%M'),
            'hora_display': s.hora.strftime('%I:%M %p'),
        })
    return jsonify(list(result.values()))


def _dia_semana(n: int) -> str:
    return ['Lunes','Martes','Miercoles','Jueves','Viernes','Sabado','Domingo'][n]


@app.route('/profile', methods=['GET', 'POST'])
@login_required
def profile():
    if request.method == 'POST':
        action = request.form.get('action')
        if action == 'update_profile':
            nuevo_correo    = request.form.get('correo', '').strip()
            nuevo_celular   = request.form.get('celular', '').strip()
            nueva_direccion = request.form.get('direccion', '').strip()
            if nuevo_correo != current_user.correo:
                if Patient.query.filter_by(correo=nuevo_correo).first():
                    flash('Ese correo ya esta registrado.', 'error')
                    return redirect(url_for('profile'))
            current_user.correo    = nuevo_correo
            current_user.celular   = nuevo_celular
            current_user.direccion = nueva_direccion
            db.session.commit()
            flash('Datos actualizados correctamente.', 'success')
        elif action == 'change_password':
            pw_actual   = request.form.get('pw_actual', '')
            pw_nueva    = request.form.get('pw_nueva', '')
            pw_confirmar = request.form.get('pw_confirmar', '')
            if not bcrypt.checkpw(pw_actual.encode(), current_user.password_hash.encode()):
                flash('La contrasena actual es incorrecta.', 'error')
            elif pw_nueva != pw_confirmar:
                flash('Las contrasenas nuevas no coinciden.', 'error')
            elif len(pw_nueva) < 6:
                flash('La contrasena debe tener al menos 6 caracteres.', 'error')
            else:
                current_user.password_hash = bcrypt.hashpw(
                    pw_nueva.encode(), bcrypt.gensalt()).decode()
                db.session.commit()
                flash('Contrasena cambiada correctamente.', 'success')
        return redirect(url_for('profile'))
    return render_template('profile.html')


# ══════════════════════════════════════════════════════════════════════════════
# PANEL ADMINISTRADOR
# ══════════════════════════════════════════════════════════════════════════════

@app.route('/admin/dashboard')
@admin_required
def admin_dashboard():
    hoy = date.today()
    stats = {
        'total':       Appointment.query.count(),
        'programadas': Appointment.query.filter_by(estado='programada').count(),
        'canceladas':  Appointment.query.filter_by(estado='cancelada').count(),
        'completadas': Appointment.query.filter_by(estado='completada').count(),
        'pacientes':   Patient.query.count(),
        'hoy':         Appointment.query.filter_by(fecha=hoy).count(),
    }
    citas_recientes = Appointment.query.order_by(
        Appointment.created_at.desc()).limit(10).all()
    return render_template('admin/dashboard_admin.html',
                           stats=stats, citas_recientes=citas_recientes)


@app.route('/admin/appointments')
@admin_required
def admin_appointments():
    filtro_estado  = request.args.get('estado', '')
    filtro_doctor  = request.args.get('doctor_id', '')
    filtro_q       = request.args.get('q', '').strip()

    query = Appointment.query
    if filtro_estado:
        query = query.filter_by(estado=filtro_estado)
    if filtro_doctor:
        query = query.filter_by(doctor_id=int(filtro_doctor))
    if filtro_q:
        query = query.join(Patient).filter(
            (Patient.nombre.ilike(f'%{filtro_q}%')) |
            (Patient.apellido.ilike(f'%{filtro_q}%')) |
            (Patient.dni.ilike(f'%{filtro_q}%'))
        )

    citas   = query.order_by(Appointment.fecha.desc(), Appointment.hora.desc()).all()
    doctores = Doctor.query.all()
    return render_template('admin/appointments_admin.html',
                           citas=citas, doctores=doctores,
                           filtro_estado=filtro_estado,
                           filtro_doctor=filtro_doctor,
                           filtro_q=filtro_q)


@app.route('/admin/appointments/<int:cita_id>')
@admin_required
def admin_appointment_detail(cita_id):
    cita  = Appointment.query.get_or_404(cita_id)
    clinic = Clinic.query.first()
    return render_template('admin/appointment_detail_admin.html',
                           cita=cita, clinic=clinic)


@app.route('/admin/appointments/<int:cita_id>/complete', methods=['POST'])
@admin_required
def admin_complete_appointment(cita_id):
    cita = Appointment.query.get_or_404(cita_id)
    if cita.estado == 'programada':
        cita.estado = 'completada'
        db.session.commit()
        _sync_to_firebase(cita)
        flash(f'Cita #{cita_id} marcada como completada.', 'success')
    else:
        flash('Solo se pueden completar citas programadas.', 'error')
    return redirect(url_for('admin_appointment_detail', cita_id=cita_id))


@app.route('/admin/appointments/<int:cita_id>/cancel', methods=['POST'])
@admin_required
def admin_cancel_appointment(cita_id):
    cita = Appointment.query.get_or_404(cita_id)
    if cita.estado == 'programada':
        slot = AvailableSlot.query.filter_by(
            doctor_id=cita.doctor_id, fecha=cita.fecha, hora=cita.hora).first()
        if slot:
            slot.disponible = True
        cita.estado = 'cancelada'
        db.session.commit()
        _sync_to_firebase(cita)
        email_cita_cancelada(cita.patient, cita)
        flash(f'Cita #{cita_id} cancelada. El paciente fue notificado.', 'success')
    else:
        flash('Esta cita no puede cancelarse.', 'error')
    return redirect(url_for('admin_appointment_detail', cita_id=cita_id))


@app.route('/admin/appointments/<int:cita_id>/reschedule', methods=['GET', 'POST'])
@admin_required
def admin_reschedule_appointment(cita_id):
    cita = Appointment.query.get_or_404(cita_id)
    if cita.estado != 'programada':
        flash('Solo se pueden reagendar citas programadas.', 'error')
        return redirect(url_for('admin_appointment_detail', cita_id=cita_id))

    doctors = Doctor.query.all()

    if request.method == 'POST':
        doctor_id = request.form.get('doctor_id', type=int)
        slot_id   = request.form.get('slot_id', type=int)

        new_slot = AvailableSlot.query.filter_by(
            id=slot_id, doctor_id=doctor_id, disponible=True).first()
        if not new_slot:
            flash('El horario ya no esta disponible. Elige otro.', 'error')
            return redirect(url_for('admin_reschedule_appointment', cita_id=cita_id))

        # Liberar el slot anterior
        old_slot = AvailableSlot.query.filter_by(
            doctor_id=cita.doctor_id, fecha=cita.fecha, hora=cita.hora).first()
        if old_slot:
            old_slot.disponible = True

        # Actualizar la cita
        cita.doctor_id = doctor_id
        cita.fecha = new_slot.fecha
        cita.hora  = new_slot.hora
        new_slot.disponible = False
        db.session.commit()

        _sync_to_firebase(cita)
        email_cita_confirmada(cita.patient, cita)

        flash(f'Cita #{cita_id} reagendada exitosamente. El paciente fue notificado.', 'success')
        return redirect(url_for('admin_appointment_detail', cita_id=cita_id))

    return render_template('admin/reschedule_admin.html', cita=cita, doctors=doctors)


@app.route('/admin/patients')
@admin_required
def admin_patients():
    q = request.args.get('q', '').strip()
    if q:
        pacientes = Patient.query.filter(
            (Patient.nombre.ilike(f'%{q}%')) |
            (Patient.apellido.ilike(f'%{q}%')) |
            (Patient.dni.ilike(f'%{q}%')) |
            (Patient.correo.ilike(f'%{q}%'))
        ).all()
    else:
        pacientes = Patient.query.order_by(Patient.created_at.desc()).all()
    return render_template('admin/patients_admin.html', pacientes=pacientes, q=q)


@app.route('/admin/patients/new', methods=['GET', 'POST'])
@admin_required
def admin_create_patient():
    if request.method == 'POST':
        tipo_doc  = request.form.get('tipo_documento', 'DNI').strip()
        dni       = request.form.get('dni', '').strip()
        nombre    = request.form.get('nombre', '').strip()
        apellido  = request.form.get('apellido', '').strip()
        correo    = request.form.get('correo', '').strip()
        celular   = request.form.get('celular', '').strip()
        direccion = request.form.get('direccion', '').strip()
        password  = request.form.get('password', '').strip()

        # Validar tipo de documento
        if tipo_doc not in ('DNI', 'C.E.', 'Pasaporte'):
            tipo_doc = 'DNI'

        # Validaciones
        if not dni or not nombre or not apellido or not correo or not password:
            flash('Los campos Documento, Nombre, Apellido, Correo y Contrasena son obligatorios.', 'error')
            return render_template('admin/create_patient_admin.html')

        if len(password) < 6:
            flash('La contrasena debe tener al menos 6 caracteres.', 'error')
            return render_template('admin/create_patient_admin.html')

        if Patient.query.filter_by(dni=dni).first():
            flash(f'Ya existe un paciente con el documento {dni}.', 'error')
            return render_template('admin/create_patient_admin.html')

        if Patient.query.filter_by(correo=correo).first():
            flash(f'Ya existe un paciente con el correo {correo}.', 'error')
            return render_template('admin/create_patient_admin.html')

        password_hash = bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()

        nuevo_paciente = Patient(
            tipo_documento=tipo_doc,
            dni=dni,
            nombre=nombre,
            apellido=apellido,
            correo=correo,
            celular=celular if celular else None,
            direccion=direccion if direccion else None,
            password_hash=password_hash,
        )
        db.session.add(nuevo_paciente)
        db.session.commit()

        flash(f'Paciente {nombre} {apellido} registrado exitosamente.', 'success')
        return redirect(url_for('admin_patients'))

    return render_template('admin/create_patient_admin.html')


@app.route('/admin/appointments/new', methods=['GET', 'POST'])
@admin_required
def admin_create_appointment():
    pacientes = Patient.query.order_by(Patient.apellido, Patient.nombre).all()
    doctores  = Doctor.query.all()

    if request.method == 'POST':
        patient_id = request.form.get('patient_id', type=int)
        doctor_id  = request.form.get('doctor_id', type=int)
        slot_id    = request.form.get('slot_id', type=int)
        notas      = request.form.get('notas', '').strip()

        # Validaciones
        if not patient_id or not doctor_id or not slot_id:
            flash('Debes seleccionar paciente, doctor y horario.', 'error')
            return render_template('admin/create_appointment_admin.html',
                                   pacientes=pacientes, doctores=doctores)

        patient = Patient.query.get_or_404(patient_id)
        slot    = AvailableSlot.query.filter_by(id=slot_id, doctor_id=doctor_id,
                                                disponible=True).first()
        if not slot:
            flash('El horario seleccionado ya no esta disponible.', 'error')
            return render_template('admin/create_appointment_admin.html',
                                   pacientes=pacientes, doctores=doctores)

        nueva_cita = Appointment(
            patient_id=patient_id,
            doctor_id=doctor_id,
            fecha=slot.fecha,
            hora=slot.hora,
            estado='programada',
            notas=notas if notas else None,
        )
        slot.disponible = False
        db.session.add(nueva_cita)
        db.session.commit()

        # Sincronizar con Firebase y enviar correo
        _sync_to_firebase(nueva_cita)
        email_cita_confirmada(patient, nueva_cita)

        flash(f'Cita agendada exitosamente para {patient.nombre} {patient.apellido}. '
              f'Se envio un correo de confirmacion.', 'success')
        return redirect(url_for('admin_appointment_detail', cita_id=nueva_cita.id))

    return render_template('admin/create_appointment_admin.html',
                           pacientes=pacientes, doctores=doctores)


@app.route('/admin/sync-firebase', methods=['POST'])
@admin_required
def admin_sync_firebase():
    if not firebase_service.is_connected():
        flash('Firebase no esta conectado. Verifica el archivo serviceAccountKey.json.', 'error')
        return redirect(url_for('admin_dashboard'))
    clinic = Clinic.query.first()
    citas  = Appointment.query.all()
    data   = []
    for c in citas:
        data.append({
            'appointment_id':   c.id,
            'patient_dni':      c.patient.dni,
            'patient_nombre':   f"{c.patient.nombre} {c.patient.apellido}",
            'patient_correo':   c.patient.correo,
            'patient_celular':  c.patient.celular or '',
            'doctor_nombre':    c.doctor.nombre,
            'especialidad':     c.doctor.especialidad,
            'fecha':            c.fecha.strftime('%Y-%m-%d'),
            'hora':             c.hora.strftime('%H:%M'),
            'estado':           c.estado,
            'clinic_nombre':    clinic.nombre if clinic else '',
            'clinic_direccion': clinic.direccion if clinic else '',
            'created_at':       c.created_at.isoformat() if c.created_at else '',
            'updated_at':       datetime.utcnow().isoformat(),
        })
    count, err = firebase_service.sync_all_appointments(data)
    if err:
        flash(f'Error al sincronizar: {err}', 'error')
    else:
        flash(f'{count} cita(s) sincronizadas con Firebase exitosamente.', 'success')
    return redirect(url_for('admin_dashboard'))


@app.route('/admin/export-csv')
@admin_required
def admin_export_csv():
    estado = request.args.get('estado', '')
    query  = Appointment.query
    if estado:
        query = query.filter_by(estado=estado)
    citas = query.order_by(Appointment.fecha.desc()).all()

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(['ID', 'Paciente', 'DNI', 'Correo', 'Celular',
                     'Doctor', 'Especialidad', 'Fecha', 'Hora', 'Estado', 'Agendada el'])
    for c in citas:
        writer.writerow([
            c.id,
            f"{c.patient.nombre} {c.patient.apellido}",
            c.patient.dni,
            c.patient.correo,
            c.patient.celular or '',
            c.doctor.nombre,
            c.doctor.especialidad,
            c.fecha.strftime('%d/%m/%Y'),
            c.hora.strftime('%H:%M'),
            c.estado,
            c.created_at.strftime('%d/%m/%Y %H:%M') if c.created_at else '',
        ])

    response = make_response(output.getvalue())
    response.headers['Content-Disposition'] = 'attachment; filename=citas.csv'
    response.headers['Content-type'] = 'text/csv; charset=utf-8'
    return response


@app.route('/admin/patients/<int:patient_id>/delete', methods=['POST'])
@admin_required
def admin_delete_patient(patient_id):
    patient = Patient.query.get_or_404(patient_id)
    nombre_completo = f"{patient.nombre} {patient.apellido}"
    # Eliminar todas las citas del paciente y liberar sus slots
    for cita in patient.appointments:
        slot = AvailableSlot.query.filter_by(
            doctor_id=cita.doctor_id, fecha=cita.fecha, hora=cita.hora).first()
        if slot and cita.estado == 'programada':
            slot.disponible = True
        # Intentar eliminar de Firebase
        try:
            firebase_service.delete_appointment(cita.id)
        except Exception:
            pass
        db.session.delete(cita)
    db.session.delete(patient)
    db.session.commit()
    flash(f'Paciente "{nombre_completo}" y todas sus citas han sido eliminados.', 'success')
    return redirect(url_for('admin_patients'))


@app.route('/admin/appointments/<int:cita_id>/delete', methods=['POST'])
@admin_required
def admin_delete_appointment(cita_id):
    cita = Appointment.query.get_or_404(cita_id)
    password = request.form.get('delete_password', '').strip()
    if password != ADMIN_DELETE_PASSWORD:
        flash('Contrasena especial incorrecta. No se elimino el registro.', 'error')
        return redirect(url_for('admin_appointment_detail', cita_id=cita_id))
    # Liberar el slot si la cita estaba programada
    if cita.estado == 'programada':
        slot = AvailableSlot.query.filter_by(
            doctor_id=cita.doctor_id, fecha=cita.fecha, hora=cita.hora).first()
        if slot:
            slot.disponible = True
    # Intentar eliminar de Firebase
    try:
        firebase_service.delete_appointment(cita.id)
    except Exception:
        pass
    db.session.delete(cita)
    db.session.commit()
    flash(f'Registro de cita #{cita_id} eliminado permanentemente.', 'success')
    return redirect(url_for('admin_appointments'))


@app.route('/admin/logout')
@admin_required
def admin_logout():
    session.pop('is_admin', None)
    flash('Sesion de administrador cerrada.', 'success')
    return redirect(url_for('login'))


# ─── Inicializar y correr ──────────────────────────────────────────────────────
if __name__ == '__main__':
    init_db(app)
    firebase_service.init_firebase()
    app.run(debug=True, port=5000)
