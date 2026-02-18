"""Room service routes - Original HMS flow"""
from flask import Blueprint, render_template, redirect, url_for, flash, request, jsonify
from flask_login import login_required
from app.extensions import db
from app.models import Room, Booking, RoomServiceOrder, RoomServiceOrderItem, MenuItem, MenuCategory
from datetime import datetime, timedelta
import json

room_service_bp = Blueprint('room_service', __name__, url_prefix='/hms/room-service')


@room_service_bp.route('/')
@login_required
def index():
    """Room service dashboard - redirect to orders"""
    return redirect(url_for('room_service.orders'))


@room_service_bp.route('/orders')
@login_required
def orders():
    """List room service orders"""
    from app.hms.routes import get_current_hotel_id
    hotel_id = get_current_hotel_id()
    
    status = request.args.get('status')
    room_number = request.args.get('room', '').strip()
    
    query = RoomServiceOrder.query.filter_by(hotel_id=hotel_id)
    
    if status:
        query = query.filter_by(status=status)
    
    if room_number:
        room = Room.query.filter_by(hotel_id=hotel_id, room_number=room_number).first()
        if room:
            query = query.filter_by(room_id=room.id)
    
    orders_list = query.order_by(RoomServiceOrder.created_at.desc()).limit(50).all()
    
    # Format for template
    out = []
    for o in orders_list:
        rn = o.room.room_number if o.room else '—'
        summary = ', '.join([f"{li.quantity}× {li.menu_item.name}" for li in o.items]) if o.items else '—'
        out.append({
            'id': o.id,
            'room_number': rn,
            'guest_name': o.guest_name or '—',
            'items_summary': summary[:80] + ('...' if len(summary) > 80 else ''),
            'total': float(o.total) if o.total else 0,
            'status': o.status,
            'created_at': o.created_at,
        })
    
    return render_template('hms/room_service/orders.html', orders=out)


@room_service_bp.route('/order/new', methods=['GET', 'POST'])
@login_required
def order_form():
    """Room service order form - guest lookup by room, menu selection"""
    from app.hms.routes import get_current_hotel_id
    hotel_id = get_current_hotel_id()
    
    if not hotel_id:
        flash("Please select a hotel first.", "warning")
        return redirect(url_for("hms.dashboard"))
    
    # Get occupied/reserved rooms with guest info
    rooms = Room.query.filter_by(hotel_id=hotel_id).filter(
        Room.status.in_(['Occupied', 'Reserved'])
    ).order_by(Room.room_number).all()
    
    room_options = []
    for r in rooms:
        guest_name = None
        b = Booking.query.filter_by(room_id=r.id).filter(
            Booking.status.in_(['Reserved', 'CheckedIn'])
        ).order_by(Booking.check_in_date.desc()).first()
        if b and b.guest:
            guest_name = b.guest.name
        room_options.append({
            'id': r.id, 
            'room_number': r.room_number, 
            'guest_name': guest_name or 'No guest'
        })
    
    # Get menu items by category
    categories = MenuCategory.query.filter_by(hotel_id=hotel_id, deleted_at=None).all()
    items = MenuItem.query.filter_by(
        hotel_id=hotel_id, 
        deleted_at=None, 
        is_available=True
    ).all()
    
    rs_items = [{'id': i.id, 'name': i.name, 'price': float(i.price), 'category_id': i.category_id} for i in items]
    
    if request.method == 'POST':
        room_id = request.form.get('room_id', type=int)
        special_instructions = request.form.get('special_instructions', '')
        delivery_slot = request.form.get('delivery_slot', 30, type=int)
        charge_to_room = request.form.get('charge_to_room') == 'on'
        items_json = request.form.get('items_json', '[]')
        
        if not room_id:
            flash("Please select a room.", "warning")
            return render_template('hms/room_service/order_form.html', 
                                 rooms=room_options, 
                                 rs_categories=categories, 
                                 rs_items=rs_items)
        
        room = Room.query.filter_by(id=room_id, hotel_id=hotel_id).first()
        if not room:
            flash("Invalid room.", "danger")
            return render_template('hms/room_service/order_form.html', 
                                 rooms=room_options, 
                                 rs_categories=categories, 
                                 rs_items=rs_items)
        
        # Get guest from booking
        booking = Booking.query.filter_by(room_id=room_id).filter(
            Booking.status.in_(['Reserved', 'CheckedIn'])
        ).first()
        guest_name = booking.guest.name if booking and booking.guest else 'Guest'
        
        try:
            line_items = json.loads(items_json)
        except:
            line_items = []
        
        if not line_items:
            flash("Please add at least one item.", "warning")
            return render_template('hms/room_service/order_form.html', 
                                 rooms=room_options, 
                                 rs_categories=categories, 
                                 rs_items=rs_items)
        
        # Create order
        order = RoomServiceOrder(
            hotel_id=hotel_id,
            room_id=room_id,
            booking_id=booking.id if booking else None,
            guest_name=guest_name,
            special_instructions=special_instructions or None,
            delivery_time=datetime.utcnow() + timedelta(minutes=delivery_slot),
            charge_to_room=charge_to_room,
        )
        db.session.add(order)
        db.session.flush()
        
        # Add items
        subtotal = 0
        for row in line_items:
            menu_item = MenuItem.query.get(row.get('id'))
            if menu_item and menu_item.hotel_id == hotel_id:
                qty = int(row.get('qty', 1))
                price = float(row.get('price', 0))
                line = RoomServiceOrderItem(
                    order_id=order.id, 
                    menu_item_id=menu_item.id, 
                    quantity=qty, 
                    unit_price=price
                )
                db.session.add(line)
                subtotal += price * qty
        
        # Calculate totals
        tax_rate = 0.18  # 18% tax
        order.subtotal = subtotal
        order.tax = subtotal * tax_rate
        order.total = order.subtotal + order.tax
        
        db.session.commit()
        
        flash("Order placed successfully.", "success")
        return redirect(url_for("room_service.orders"))
    
    return render_template('hms/room_service/order_form.html', 
                         rooms=room_options, 
                         rs_categories=categories, 
                         rs_items=rs_items)


@room_service_bp.route('/order/<int:order_id>/status', methods=['POST'])
@login_required
def order_status(order_id):
    """Update room service order status"""
    from app.hms.routes import require_hotel_access
    order = RoomServiceOrder.query.get_or_404(order_id)
    
    if not require_hotel_access(order.hotel_id):
        return jsonify({'success': False, 'error': 'Access denied'}), 403
    
    data = request.get_json(force=True, silent=True) or request.form
    status = data.get('status')
    
    valid_statuses = ['pending', 'accepted', 'preparing', 'ready', 'out_for_delivery', 'delivered']
    if status not in valid_statuses:
        return jsonify({'success': False, 'error': 'Invalid status'}), 400
    
    order.status = status
    if status == 'delivered':
        order.delivered_at = datetime.utcnow()
    
    db.session.commit()
    return jsonify({'success': True, 'status': order.status})


@room_service_bp.route('/order/<int:order_id>')
@login_required
def order_detail(order_id):
    """Room service order detail"""
    from app.hms.routes import require_hotel_access
    order = RoomServiceOrder.query.get_or_404(order_id)
    
    if not require_hotel_access(order.hotel_id):
        flash("Access denied.", "danger")
        return redirect(url_for("room_service.orders"))
    
    return render_template('hms/room_service/order_detail.html', order=order)


@room_service_bp.route('/kitchen')
@login_required
def kitchen():
    """Kitchen view for room service orders"""
    from app.hms.routes import get_current_hotel_id
    hotel_id = get_current_hotel_id()
    
    pending = RoomServiceOrder.query.filter_by(
        hotel_id=hotel_id, status='pending'
    ).order_by(RoomServiceOrder.created_at).all()
    
    preparing = RoomServiceOrder.query.filter_by(
        hotel_id=hotel_id, status='preparing'
    ).order_by(RoomServiceOrder.created_at).all()
    
    ready = RoomServiceOrder.query.filter_by(
        hotel_id=hotel_id, status='ready'
    ).order_by(RoomServiceOrder.created_at).all()
    
    return render_template('hms/room_service/kitchen.html', 
                         pending=pending, preparing=preparing, ready=ready)


@room_service_bp.route('/delivery')
@login_required
def delivery():
    """Delivery tracking"""
    from app.hms.routes import get_current_hotel_id
    hotel_id = get_current_hotel_id()
    
    orders = RoomServiceOrder.query.filter_by(
        hotel_id=hotel_id
    ).filter(
        RoomServiceOrder.status.in_(['ready', 'out_for_delivery', 'delivered'])
    ).order_by(RoomServiceOrder.delivery_time).all()
    
    return render_template('hms/room_service/delivery.html', orders=orders)


@room_service_bp.route('/delivery/<int:order_id>/assign', methods=['POST'])
@login_required
def delivery_assign(order_id):
    """Assign staff to delivery"""
    from app.hms.routes import require_hotel_access
    order = RoomServiceOrder.query.get_or_404(order_id)
    
    if not require_hotel_access(order.hotel_id):
        return jsonify({'success': False, 'error': 'Access denied'}), 403
    
    staff_id = request.form.get('staff_id') or (request.json or {}).get('staff_id')
    if staff_id:
        order.assigned_to = int(staff_id)
        db.session.commit()
    
    return jsonify({'success': True})
