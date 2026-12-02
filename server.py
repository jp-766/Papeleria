import os
import uuid
import json
from decimal import Decimal, InvalidOperation
from flask import Flask, render_template, request, redirect, url_for, flash, session
from flask_mysqldb import MySQL
from flask_wtf.csrf import CSRFProtect
from dotenv import load_dotenv
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename

load_dotenv()

app = Flask(__name__)

app.config['UPLOAD_FOLDER']= os.path.join(app.static_folder, 'img', 'productos')
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

app.config['SECRET_KEY'] = os.getenv('SECRET_KEY')

app.config['MYSQL_HOST'] = os.getenv('DB_HOST')
app.config['MYSQL_USER'] = os.getenv('DB_USER')
app.config['MYSQL_PASSWORD'] = os.getenv('DB_PASSWORD')
app.config['MYSQL_DB'] = os.getenv('DB_NAME')
app.config['MYSQL_CURSORCLASS'] = 'DictCursor'

csrf = CSRFProtect(app)

mysql = MySQL(app)

# Verificar si el usuario tiene el rol permitido
def requiere_rol(*roles_permitidos): 
    if 'id_usuario' not in session:
        flash('Inicia sesión para continuar', 'warning')
        return False

    if session.get('id_rol') not in roles_permitidos:
        flash('No tienes permisos para realizar esta acción', 'danger')
        return False

    return True

@app.route('/')
def inicio():
    return render_template('index.html')

# Iniciar sesión
@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        correo = request.form.get('lCorreo', '').strip()
        password = request.form.get('lPass', '')

        try:
            cursor = mysql.connection.cursor()
            cursor.execute("""SELECT id_usuario, nombre, apellidos, email, pass_hash, id_rol FROM usuarios WHERE email = %s""",(correo,)) 
            usuario = cursor.fetchone()
            cursor.close()

            if usuario and check_password_hash(usuario['pass_hash'], password):
                session['id_usuario'] = usuario['id_usuario']
                session['nombre'] = usuario['nombre']
                session['id_rol'] = usuario['id_rol']

                flash('Bienvenido a Papelia', 'success')
                return redirect(url_for('perfil'))

            flash('Correo o contraseña incorrectos', 'danger')

        except Exception as error:
            print('Error al iniciar sesión:', error)
            flash('No fue posible iniciar sesión', 'danger')

    return render_template('login.html')


# Registro de usuarios
@app.route('/registro', methods=['GET', 'POST'])
def registro():
    if request.method == 'POST':
        nombre = request.form.get('nombre', '').strip()
        correo = request.form.get('correo', '').strip()
        password = request.form.get('password', '')
        confirmar = request.form.get('confirmar_password', '')

        if not nombre or not correo or not password:
            flash('Completa todos los campos', 'warning')
            return redirect(url_for('registro'))

        if password != confirmar:
            flash('Las contraseñas no coinciden', 'danger')
            return redirect(url_for('registro'))

        if len(password) < 8:
            flash('La contraseña debe tener al menos 8 caracteres', 'warning')
            return redirect(url_for('registro'))

        try:
            cursor = mysql.connection.cursor()

            cursor.execute(
                'SELECT id_usuario FROM usuarios WHERE email = %s',
                (correo,)
            )

            if cursor.fetchone():
                cursor.close()
                flash('Este correo ya está registrado', 'warning')
                return redirect(url_for('registro'))

            cursor.execute("SELECT id_rol FROM roles WHERE nombre_rol = %s", ('Cliente',))
            rol = cursor.fetchone()

            if not rol:
                cursor.close()
                flash('No se encontró el rol Cliente', 'danger')
                return redirect(url_for('registro'))

            password_hash = generate_password_hash(password)

            cursor.execute("""INSERT INTO usuarios (nombre, apellidos, email, pass_hash, id_rol) VALUES (%s, %s, %s, %s, %s)""", 
                           (nombre, '', correo, password_hash, rol['id_rol']))

            mysql.connection.commit()
            cursor.close()

            flash('Registro realizado correctamente', 'success')
            return redirect(url_for('login'))

        except Exception as error:
            mysql.connection.rollback()
            print('Error en el registro:', error)
            flash('Ocurrió un error al registrar el usuario', 'danger')

    return render_template('formulario.html')


# Perfil del usuario
@app.route('/perfil')
def perfil():
    if 'id_usuario' not in session:
        flash('Inicia sesión para acceder al perfil', 'warning')
        return redirect(url_for('login'))

    try:
        cursor = mysql.connection.cursor()
        cursor.execute("""SELECT u.id_usuario, u.nombre, u.apellidos, u.email AS correo, r.nombre_rol AS rol FROM usuarios u 
            INNER JOIN roles r ON u.id_rol = r.id_rol WHERE u.id_usuario = %s""", (session['id_usuario'],))
        usuario = cursor.fetchone()
        cursor.close()

        if not usuario:
            session.clear()
            flash('No se encontró el usuario', 'danger')
            return redirect(url_for('login'))

        return render_template('perfil.html', usuario=usuario)

    except Exception as error:
        print('Error al cargar el perfil:', error)
        flash('No fue posible cargar el perfil', 'danger')
        return redirect(url_for('inicio'))


# Cerrar sesión
@app.route('/logout')
def logout():
    session.clear()
    flash('Sesión cerrada correctamente', 'success')
    return redirect(url_for('inicio'))

@app.route('/acercade')
def acercade():
    return render_template('acercade.html')

@app.route('/contacto')
def contacto():
    return render_template('contacto.html')

# Catálogo de productos
@app.route('/catalogo')
def catalogo():
    try:
        cursor = mysql.connection.cursor()
        cursor.execute("""SELECT p.id_producto, p.nombre, p.precio, p.stock, p.imagen, c.nombre AS categoria FROM productos p 
            INNER JOIN categorias c ON p.id_categoria = c.id_categoria ORDER BY p.nombre""")
        productos = cursor.fetchall()
        cursor.close()

        return render_template('catalogo.html', productos=productos)

    except Exception as error:
        print('Error al cargar el catálogo:', error)
        flash('No fue posible cargar el catálogo', 'danger')
        return redirect(url_for('inicio'))


@app.route('/carrito')
def carrito():
    if not requiere_rol(3):
        return redirect(url_for('inicio'))

    cursor = None

    try:
        cursor = mysql.connection.cursor()

        carrito_sesion = session.get('carrito', [])
        carrito_productos = []
        total = Decimal('0.00')

        for item in carrito_sesion:
            id_producto = item.get('id_producto')
            cantidad = item.get('cantidad')

            if (type(id_producto) is not int or id_producto <= 0
                    or type(cantidad) is not int or cantidad <= 0):
                continue

            cursor.execute("""SELECT id_producto, nombre, precio, stock FROM productos
                WHERE id_producto = %s""", (id_producto,))

            producto = cursor.fetchone()

            if not producto:
                continue

            precio = Decimal(str(producto['precio']))
            subtotal = precio * cantidad

            carrito_productos.append({
                'id_producto': producto['id_producto'],
                'nombre': producto['nombre'],
                'precio': precio,
                'cantidad': cantidad,
                'subtotal': subtotal
            })

            total += subtotal

            if cantidad > producto['stock']:
                flash(f"Stock insuficiente para {producto['nombre']}",'warning')

        return render_template('carrito.html', carrito=carrito_productos,total=total)

    except Exception as error:
        print('Error al cargar el carrito:', error)
        flash('No fue posible cargar el carrito', 'danger')
        return redirect(url_for('catalogo'))

    finally:
        if cursor:
            cursor.close()

@app.route('/agregar_carrito/<int:id_producto>', methods=['POST'])
def agregar_carrito(id_producto):
    if not requiere_rol(3):
        return redirect(url_for('inicio'))

    cursor = None

    try:
        cursor = mysql.connection.cursor()

        cursor.execute("""SELECT id_producto, nombre, stock FROM productos WHERE id_producto = %s""", (id_producto,))

        producto = cursor.fetchone()

        if not producto:
            flash('El producto no existe', 'danger')
            return redirect(url_for('catalogo'))

        if producto['stock'] <= 0:
            flash('Este producto no tiene existencias', 'warning')
            return redirect(url_for('catalogo'))

        carrito = session.get('carrito', [])
        encontrado = False

        for item in carrito:
            if item['id_producto'] == id_producto:
                if item['cantidad'] >= producto['stock']:
                    flash('No hay más existencias disponibles', 'warning')
                    return redirect(url_for('catalogo'))

                item['cantidad'] += 1
                encontrado = True
                break

        if not encontrado:
            carrito.append({
                'id_producto': id_producto,
                'cantidad': 1})

        session['carrito'] = carrito

        flash('Producto agregado al carrito', 'success')
        return redirect(url_for('catalogo'))

    except Exception as error:
        print('Error al agregar al carrito:', error)
        flash('No fue posible agregar el producto', 'danger')
        return redirect(url_for('catalogo'))

    finally:
        if cursor:
            cursor.close()


@app.route('/quitar_carrito/<int:id_producto>', methods=['POST'])
def quitar_carrito(id_producto):
    if not requiere_rol(3):
        return redirect(url_for('inicio'))

    carrito = session.get('carrito', [])

    carrito = [
        item for item in carrito
        if item.get('id_producto') != id_producto
    ]

    session['carrito'] = carrito

    flash('Producto eliminado del carrito', 'success')
    return redirect(url_for('carrito'))


# Punto de venta
@app.route('/ventas')
def ventas():
    if not requiere_rol(1, 2):
        return redirect(url_for('inicio'))

    try:
        cursor = mysql.connection.cursor()

        cursor.execute("""SELECT id_producto, nombre, precio, stock FROM productos 
            WHERE stock > 0 ORDER BY nombre""")

        productos = cursor.fetchall()
        cursor.close()

        return render_template('ventas.html', productos=productos)

    except Exception as error:
        print('Error al cargar el punto de venta:', error)
        flash('No fue posible cargar el punto de venta', 'danger')
        return redirect(url_for('inicio'))
        

# Registrar una venta
@app.route('/registrar_venta', methods=['POST'])
def registrar_venta():
    if not requiere_rol(1, 2):
        return redirect(url_for('inicio'))

    cursor = None

    try:
        datos = json.loads(request.form.get('productos', ''))

        if not isinstance(datos, list) or not datos:
            flash('El carrito está vacío', 'warning')
            return redirect(url_for('ventas'))

        ids = set()

        for item in datos:
            if not isinstance(item, dict):
                flash('Los datos de la venta no son válidos', 'danger')
                return redirect(url_for('ventas'))

            id_producto = item.get('id_producto')
            cantidad = item.get('cantidad')

            if (type(id_producto) is not int or id_producto <= 0
                or type(cantidad) is not int or cantidad <= 0):
                flash('Los datos de la venta no son válidos', 'danger')
                return redirect(url_for('ventas'))

            if id_producto in ids:
                flash('Hay productos duplicados en la venta', 'danger')
                return redirect(url_for('ventas'))

            ids.add(id_producto)

        cursor = mysql.connection.cursor()
        cursor.execute("START TRANSACTION")

        productos_venta = []
        total = Decimal('0.00')

        for item in datos:
            cursor.execute("""SELECT id_producto, nombre, precio, stock FROM productos
                WHERE id_producto = %s FOR UPDATE""", (item['id_producto'],))

            producto = cursor.fetchone()

            if not producto:
                mysql.connection.rollback()
                flash('Uno de los productos no existe', 'danger')
                return redirect(url_for('ventas'))

            cantidad = item['cantidad']

            if producto['stock'] < cantidad:
                mysql.connection.rollback()
                flash(f"Stock insuficiente para {producto['nombre']}",'warning')
                return redirect(url_for('ventas'))

            precio = Decimal(str(producto['precio']))
            total += precio * cantidad

            productos_venta.append({
                'id_producto': producto['id_producto'],
                'cantidad': cantidad,
                'precio': precio})

        cursor.execute("""INSERT INTO ventas (id_empleado, id_cliente, total)
            VALUES (%s, NULL, %s)""", (session['id_usuario'], total))

        id_venta = cursor.lastrowid

        for producto in productos_venta:
            cursor.execute("""INSERT INTO detalle_venta (id_venta, id_producto, cantidad, precio_unitario)
                VALUES (%s, %s, %s, %s)""",(
                id_venta,
                producto['id_producto'],
                producto['cantidad'],
                producto['precio']
            ))

            cursor.execute("""UPDATE productos SET stock = stock - %s WHERE id_producto = %s 
                AND stock >= %s""", (
                producto['cantidad'],
                producto['id_producto'],
                producto['cantidad']))

            if cursor.rowcount != 1:
                raise Exception('No fue posible actualizar el inventario')

        mysql.connection.commit()

        flash('Venta registrada correctamente', 'success')
        return redirect(url_for('ventas'))

    except (ValueError, TypeError, KeyError):
        mysql.connection.rollback()
        flash('Los datos de la venta no son válidos', 'danger')
        return redirect(url_for('ventas'))

    except Exception as error:
        mysql.connection.rollback()
        print('Error al registrar la venta:', error)
        flash('No fue posible registrar la venta', 'danger')
        return redirect(url_for('ventas'))

    finally:
        if cursor:
            cursor.close()


@app.route('/confirmar_compra', methods=['POST'])
def confirmar_compra():
    if not requiere_rol(3):
        return redirect(url_for('inicio'))

    cursor = None

    try:
        carrito = session.get('carrito', [])

        if not isinstance(carrito, list) or not carrito:
            flash('Tu carrito está vacío', 'warning')
            return redirect(url_for('carrito'))

        ids = set()

        for item in carrito:
            if not isinstance(item, dict):
                flash('Los datos de la compra no son válidos', 'danger')
                return redirect(url_for('carrito'))

            id_producto = item.get('id_producto')
            cantidad = item.get('cantidad')

            if (type(id_producto) is not int or id_producto <= 0
                or type(cantidad) is not int or cantidad <= 0):
                flash('Los datos de la compra no son válidos', 'danger')
                return redirect(url_for('carrito'))

            if id_producto in ids:
                flash('Hay productos duplicados en el carrito', 'danger')
                return redirect(url_for('carrito'))

            ids.add(id_producto)

        cursor = mysql.connection.cursor()
        cursor.execute("START TRANSACTION")

        productos_compra = []
        total = Decimal('0.00')

        for item in carrito:
            cursor.execute("""SELECT id_producto, nombre, precio, stock FROM productos
                WHERE id_producto = %s FOR UPDATE""", (item['id_producto'],))

            producto = cursor.fetchone()

            if not producto:
                mysql.connection.rollback()
                flash('Uno de los productos ya no existe', 'danger')
                return redirect(url_for('carrito'))

            cantidad = item['cantidad']

            if producto['stock'] < cantidad:
                mysql.connection.rollback()
                flash(f"Stock insuficiente para {producto['nombre']}",'warning')
                return redirect(url_for('carrito'))

            precio = Decimal(str(producto['precio']))
            total += precio * cantidad

            productos_compra.append({
                'id_producto': producto['id_producto'],
                'cantidad': cantidad,
                'precio': precio
            })

        cursor.execute("""INSERT INTO ventas (id_empleado, id_cliente, total) VALUES (NULL, %s, %s)""",
            (session['id_usuario'], total))

        id_venta = cursor.lastrowid

        for producto in productos_compra:
            cursor.execute("""INSERT INTO detalle_venta (id_venta, id_producto, cantidad, precio_unitario)
                VALUES (%s, %s, %s, %s)""", (
                id_venta,
                producto['id_producto'],
                producto['cantidad'],
                producto['precio']
            ))

            cursor.execute("""UPDATE productos SET stock = stock - %s
                WHERE id_producto = %s AND stock >= %s""", (
                producto['cantidad'],
                producto['id_producto'],
                producto['cantidad']
            ))

            if cursor.rowcount != 1:
                raise Exception('No fue posible actualizar el inventario')

        mysql.connection.commit()

        session['carrito'] = []

        flash('¡Tu compra se realizó correctamente!', 'success')
        return redirect(url_for('carrito'))

    except (ValueError, TypeError, KeyError):
        mysql.connection.rollback()
        flash('Los datos de la compra no son válidos', 'danger')
        return redirect(url_for('carrito'))

    except Exception as error:
        mysql.connection.rollback()
        print('Error al confirmar la compra:', error)
        flash('No fue posible completar tu compra', 'danger')
        return redirect(url_for('carrito'))

    finally:
        if cursor:
            cursor.close()


# Historial de las ventas
@app.route('/historial_ventas')
def historial_ventas():
    if not requiere_rol(1, 2):
        return redirect(url_for('inicio'))

    try:
        cursor = mysql.connection.cursor()
        cursor.execute("""SELECT v.id_venta, v.fecha, v.total, u.nombre AS empleado FROM ventas v
            INNER JOIN usuarios u ON v.id_empleado = u.id_usuario ORDER BY v.fecha DESC""")

        ventas = cursor.fetchall()
        cursor.close()

        return render_template(
            'historial_ventas.html',
            ventas=ventas)

    except Exception as error:
        print('Error al consultar el historial:', error)
        flash('No fue posible cargar el historial de ventas', 'danger')
        return redirect(url_for('ventas'))


# Detalle de una venta
@app.route('/detalle_venta/<int:id_venta>')
def detalle_venta(id_venta):
    if not requiere_rol(1, 2):
        return redirect(url_for('inicio'))

    try:
        cursor = mysql.connection.cursor()
        cursor.execute("""SELECT v.id_venta, v.fecha, v.total, u.nombre AS empleado
            FROM ventas v INNER JOIN usuarios u ON v.id_empleado = u.id_usuario 
            WHERE v.id_venta = %s""", (id_venta,))

        venta = cursor.fetchone()

        if not venta:
            cursor.close()
            flash('La venta no existe', 'warning')
            return redirect(url_for('historial_ventas'))

        cursor.execute("""SELECT p.nombre, dv.cantidad, dv.precio_unitario, (dv.cantidad * dv.precio_unitario) AS subtotal
            FROM detalle_venta dv INNER JOIN productos p ON dv.id_producto = p.id_producto
            WHERE dv.id_venta = %s""", (id_venta,))

        detalles = cursor.fetchall()
        cursor.close()

        return render_template(
            'detalle_venta.html',
            venta=venta,
            detalles=detalles
        )

    except Exception as error:
        print('Error al consultar el detalle de la venta:', error)
        flash('No fue posible consultar el detalle', 'danger')
        return redirect(url_for('historial_ventas'))


# Reportes de ventas
@app.route('/reportes')
def reportes():
    if not requiere_rol(1, 2):
        return redirect(url_for('inicio'))

    try:
        cursor = mysql.connection.cursor()

        cursor.execute("""SELECT COUNT(*) AS total_ventas, COALESCE(SUM(total), 0) AS ingresos_totales,
                COALESCE(AVG(total), 0) AS promedio_venta FROM ventas""")

        resumen = cursor.fetchone()

        cursor.execute("""SELECT COUNT(*) AS ventas_hoy, COALESCE(SUM(total), 0) AS ingresos_hoy
            FROM ventas WHERE DATE(fecha) = CURDATE()""")

        hoy = cursor.fetchone()

        cursor.execute("""SELECT p.nombre, SUM(dv.cantidad) AS cantidad_vendida FROM detalle_venta dv
            INNER JOIN productos p ON dv.id_producto = p.id_producto GROUP BY p.id_producto, p.nombre
            ORDER BY cantidad_vendida DESC LIMIT 5""")

        productos = cursor.fetchall()

        cursor.close()

        return render_template('reportes.html',
            resumen=resumen,
            hoy=hoy,
            productos=productos)

    except Exception as error:
        print('Error al generar reportes:', error)
        flash('No fue posible generar los reportes', 'danger')
        return redirect(url_for('inicio'))


# Inventario: registrar productos
@app.route('/inventario', methods=['GET', 'POST'])
def inventario():
    if not requiere_rol(1, 2):
        return redirect(url_for('inicio'))

    cursor = None

    try:
        cursor = mysql.connection.cursor()

        if request.method == 'POST':
            nombre = request.form.get('nombre', '').strip()
            precio = request.form.get('precio', '').strip()
            stock = request.form.get('stock', '').strip()
            id_categoria = request.form.get('id_categoria', '').strip()

            if not nombre or not precio or not stock or not id_categoria:
                flash('Completa todos los campos', 'warning')
            else:
                try:
                    precio = Decimal(precio)
                    stock = int(stock)
                    id_categoria = int(id_categoria)

                    if not precio.is_finite() or precio <= 0 or stock < 0:
                        raise ValueError('Valores inválidos')

                    if len(nombre) > 100:
                        raise ValueError('Nombre demasiado largo')

                    cursor.execute("SELECT id_categoria FROM categorias WHERE id_categoria = %s", 
                                   (id_categoria,))

                    if not cursor.fetchone():
                        flash('La categoría seleccionada no existe', 'danger')
                    else:
                        cursor.execute("""INSERT INTO productos (nombre, precio, stock, id_categoria)
                            VALUES (%s, %s, %s, %s)""", (nombre, precio, stock, id_categoria))

                        mysql.connection.commit()
                        flash('Producto registrado correctamente', 'success')

                except (ValueError, TypeError):
                    flash('Verifica que el precio, stock y categoría sean válidos', 'danger')

        cursor.execute("""SELECT id_categoria, nombre FROM categorias ORDER BY nombre""")
        categorias = cursor.fetchall()

        cursor.execute("""SELECT p.id_producto, p.nombre, p.precio, p.stock, c.nombre AS categoria 
            FROM productos p INNER JOIN categorias c ON p.id_categoria = c.id_categoria ORDER BY p.nombre""")
        productos = cursor.fetchall()


        return render_template('inventario.html', categorias=categorias, productos=productos)

    except Exception as error:
        mysql.connection.rollback()
        print('Error en inventario:', error)
        flash('No fue posible procesar el inventario', 'danger')
        return redirect(url_for('inicio'))

    finally:
        if cursor:
            cursor.close()


# Editar los productos del inventario
@app.route('/editar_producto/<int:id_producto>', methods=['GET', 'POST'])
def editar_producto(id_producto):

    if not requiere_rol(1, 2):
        return redirect(url_for('inicio'))

    cursor = None

    try:
        cursor = mysql.connection.cursor()

        cursor.execute("""SELECT id_producto, nombre, precio, stock, id_categoria
            FROM productos WHERE id_producto = %s""", (id_producto,))

        producto = cursor.fetchone()

        if not producto:
            flash('El producto no existe', 'danger')
            return redirect(url_for('inventario'))
        
        if request.method == 'POST':

            nombre = request.form.get('nombre', '').strip()
            precio = request.form.get('precio', '').strip()
            stock = request.form.get('stock', '').strip()
            id_categoria = request.form.get('id_categoria', '').strip()

            if not nombre or not precio or not stock or not id_categoria:
                flash('Completa todos los campos', 'warning')

            else:
                try:
                    precio = Decimal(precio)
                    stock = int(stock)
                    id_categoria = int(id_categoria)

                    if (not precio.is_finite() or precio <= 0 or stock < 0 or len(nombre) > 100):
                        raise ValueError

                    cursor.execute("""SELECT id_categoria FROM categorias WHERE id_categoria = %s""", (id_categoria,))

                    if not cursor.fetchone():
                        flash('La categoría seleccionada no existe', 'danger')

                    else:
                        cursor.execute("""UPDATE productos SET nombre = %s, precio = %s, stock = %s, 
                            id_categoria = %s WHERE id_producto = %s""", 
                            (nombre, precio, stock, id_categoria, id_producto))

                        mysql.connection.commit()
                        flash('Producto actualizado correctamente', 'success')
                        return redirect(url_for('inventario'))

                except (ValueError, TypeError):
                    flash('Verifica que los datos sean válidos', 'danger')

        cursor.execute("""SELECT id_categoria, nombre FROM categorias ORDER BY nombre""")

        categorias = cursor.fetchall()

        return render_template('editar_producto.html', producto=producto,categorias=categorias)

    except Exception as error:
        mysql.connection.rollback()
        print('Error al editar producto:', error)
        flash('No fue posible editar el producto', 'danger')
        return redirect(url_for('inventario'))

    finally:
        if cursor:
            cursor.close()

#Eliminar productos del inventario
@app.route('/eliminar_producto/<int:id_producto>', methods={'POST'})
def eliminar_producto(id_producto):

    if not requiere_rol(1):
        return redirect(url_for('inicio'))

    cursor = None

    try:
        cursor = mysql.connection.cursor()

        cursor.execute("""SELECT id_producto FROM productos WHERE id_producto = %s""", (id_producto,))

        producto = cursor.fetchone()

        if not producto:
            flash('El producto no existe', 'danger')
            return redirect(url_for('inventario'))

        cursor.execute("""SELECT 1 FROM detalle_venta WHERE id_producto = %s LIMIT 1""", (id_producto,))     

        if cursor.fetchone():
            flash('No se puede eliminar: el producto está relacionado con una venta', 'warning')
            return redirect(url_for('inventario'))

        cursor.execute("DELETE FROM productos WHERE id_producto = %s", (id_producto,))

        mysql.connection.commit()
        flash('Producto eliminado correctamente', 'success')
        return redirect(url_for('inventario'))

    except Exception as error:
        mysql.connection.rollback()
        print('Error al eliminar producto:', error)

        flash('No fue posible eliminar el producto', 'danger')
        return redirect(url_for('inventario'))

    finally:
        if cursor:
            cursor.close()

# Ejecutar el servidor
if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000, debug=True)
