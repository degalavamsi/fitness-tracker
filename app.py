from flask import Flask, render_template, request, redirect, url_for, session, flash, jsonify
from flask_pymongo import PyMongo
from werkzeug.security import generate_password_hash, check_password_hash
from bson.objectid import ObjectId
from datetime import datetime, timedelta
import os
import json
import re

app = Flask(__name__)
app.secret_key = os.urandom(24)
app.config["MONGO_URI"] = "mongodb+srv://sai:Vamsi%4027@sai.hnhb1jk.mongodb.net/?retryWrites=true&w=majority&appName=sai"
mongo = PyMongo(app)
# Ensure mongo.db is a valid Database object. If the URI doesn't include a
# default database name flask-pymongo leaves `mongo.db` as None which causes
# AttributeError: 'NoneType' object has no attribute 'users' when routes try
# to access `mongo.db.users`. Try to get the default DB from the client, or
# fall back to a configured MONGO_DBNAME or a safe default.
if getattr(mongo, 'db', None) is None:
    try:
        # If the URI included a default DB this will return it.
        mongo.db = mongo.cx.get_default_database()
    except Exception:
        # Try configured DB name
        dbname = app.config.get('MONGO_DBNAME')
        if dbname:
            mongo.db = mongo.cx[dbname]
        else:
            # Final fallback to a sensible default database name so the app
            # can still run locally. Recommend setting MONGO_DBNAME in
            # production or including the DB in MONGO_URI.
            fallback_db = 'fitness_app'
            mongo.db = mongo.cx[fallback_db]
            app.logger.warning(
                "No default MongoDB database configured; using fallback '%s'. "
                "Set MONGO_DBNAME or include a database in MONGO_URI to avoid this.",
                fallback_db
            )

# User Routes
@app.route('/')
def index():
    if 'user_id' in session:
        return redirect(url_for('dashboard'))
    return render_template('index.html')

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        users = mongo.db.users
        existing_user = users.find_one({'email': request.form['email']})
        
        if existing_user is None:
            password_hash = generate_password_hash(request.form['password'])
            user_data = {
                'name': request.form['name'],
                'email': request.form['email'],
                'password': password_hash,
                'age': int(request.form['age']),
                'gender': request.form['gender'],
                'height': float(request.form['height']),
                'weight': float(request.form['weight']),
                'goal_type': request.form['goal_type'],
                'created_at': datetime.now(),
                'role': 'user'
            }
            user_id = users.insert_one(user_data).inserted_id
            session['user_id'] = str(user_id)
            session['user_name'] = request.form['name']
            session['role'] = 'user'
            flash('Registration successful!', 'success')
            return redirect(url_for('dashboard'))
        
        flash('Email already exists!', 'danger')
    return render_template('register.html')

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        users = mongo.db.users
        email = request.form['email']
        password = request.form['password']
        
        login_user = users.find_one({'email': email})
        
        if login_user:
            if check_password_hash(login_user['password'], password):
                session['user_id'] = str(login_user['_id'])
                session['user_name'] = login_user['name']
                session['role'] = login_user.get('role', 'user')
                
                if session['role'] == 'admin':
                    return redirect(url_for('admin_dashboard'))
                return redirect(url_for('dashboard'))
            
        flash('Invalid email/password combination', 'danger')
    return render_template('login.html')

@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('index'))

@app.route('/profile', methods=['GET', 'POST'])
def profile():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    users = mongo.db.users
    user = users.find_one({'_id': ObjectId(session['user_id'])})
    
    if request.method == 'POST':
        updated_data = {
            'name': request.form['name'],
            'age': int(request.form['age']),
            'gender': request.form['gender'],
            'height': float(request.form['height']),
            'weight': float(request.form['weight']),
            'goal_type': request.form['goal_type']
        }
        
        users.update_one({'_id': ObjectId(session['user_id'])}, {'$set': updated_data})
        session['user_name'] = request.form['name']
        flash('Profile updated successfully!', 'success')
        return redirect(url_for('profile'))
    
    return render_template('profile.html', user=user)

# Dashboard Routes
@app.route('/dashboard')
def dashboard():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    users = mongo.db.users
    user = users.find_one({'_id': ObjectId(session['user_id'])})
    
    # Calculate BMI
    height_m = user['height'] / 100  # Convert cm to m
    bmi = round(user['weight'] / (height_m * height_m), 2)
    
    # Determine BMI category
    if bmi < 18.5:
        bmi_category = "Underweight"
    elif bmi < 25:
        bmi_category = "Normal"
    elif bmi < 30:
        bmi_category = "Overweight"
    else:
        bmi_category = "Obese"
    
    # Get recent workouts
    workouts = list(mongo.db.workouts.find({'user_id': session['user_id']}).sort('date', -1).limit(5))
    
    # Get recent meals
    meals = list(mongo.db.meals.find({'user_id': session['user_id']}).sort('date', -1).limit(5))
    
    # Calculate total calories for today
    today = datetime.now().strftime('%Y-%m-%d')
    today_meals = mongo.db.meals.find({
        'user_id': session['user_id'],
        'date': {'$regex': f'^{today}'}
    })
    
    calories_consumed = sum(meal.get('calories', 0) for meal in today_meals)
    
    # Calculate calories burned today
    today_workouts = mongo.db.workouts.find({
        'user_id': session['user_id'],
        'date': {'$regex': f'^{today}'}
    })
    
    calories_burned = sum(workout.get('calories_burned', 0) for workout in today_workouts)
    
    return render_template('dashboard.html', 
                          user=user, 
                          bmi=bmi, 
                          bmi_category=bmi_category,
                          workouts=workouts,
                          meals=meals,
                          calories_consumed=calories_consumed,
                          calories_burned=calories_burned)

# Diet Management Routes
@app.route('/diet', methods=['GET', 'POST'])
def diet():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    if request.method == 'POST':
        # Process the form data
        food_items_list = []
        
        # Get all food items from the form
        form_keys = request.form.keys()
        food_item_keys = [key for key in form_keys if key.startswith('food_items[')]
        
        # Group food items by index
        food_items_dict = {}
        for key in food_item_keys:
            # Extract index and property from key like 'food_items[0][name]'
            parts = key.replace('food_items[', '').replace(']', ' ').split()
            index = parts[0]
            prop = parts[1].replace('[', '').replace(']', '')
            
            if index not in food_items_dict:
                food_items_dict[index] = {}
            
            food_items_dict[index][prop] = request.form[key]
        
        # Convert to list of food items
        for index in food_items_dict:
            food_items_list.append(food_items_dict[index])
        
        # Create meal data
        meal_data = {
            'user_id': session['user_id'],
            'meal_name': request.form['meal_name'],
            'meal_date': request.form['meal_date'],
            'food_items': food_items_list,
            'calories': int(request.form['calories']),
            'protein': float(request.form['protein']),
            'carbs': float(request.form['carbs']),
            'fats': float(request.form['fats']),
            'notes': request.form.get('notes', ''),
            'date': datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        }
        
        mongo.db.meals.insert_one(meal_data)
        flash('Meal added successfully!', 'success')
        return redirect(url_for('diet'))
    
    # Get user's goal type for diet suggestions
    user = mongo.db.users.find_one({'_id': ObjectId(session['user_id'])})
    goal_type = user['goal_type']
    
    # Diet suggestions based on goal
    diet_suggestions = get_diet_suggestions(goal_type)
    
    # Get meal history
    meals = list(mongo.db.meals.find({'user_id': session['user_id']}).sort('date', -1))
    
    # Calculate daily totals
    today = datetime.now().strftime('%Y-%m-%d')
    today_meals = mongo.db.meals.find({
        'user_id': session['user_id'],
        'date': {'$regex': f'^{today}'}
    })
    
    daily_calories = sum(meal.get('calories', 0) for meal in today_meals)
    daily_protein = sum(meal.get('protein', 0) for meal in today_meals)
    daily_carbs = sum(meal.get('carbs', 0) for meal in today_meals)
    daily_fats = sum(meal.get('fats', 0) for meal in today_meals)
    
    return render_template('diet.html', 
                          user=user,
                          meals=meals, 
                          diet_suggestions=diet_suggestions,
                          daily_calories=daily_calories,
                          daily_protein=daily_protein,
                          daily_carbs=daily_carbs,
                          daily_fats=daily_fats,
                          today=datetime.now().strftime('%Y-%m-%d'))

def get_diet_suggestions(goal_type):
    suggestions = {
        'weight_loss': {
            'title': 'Weight Loss Diet Suggestions',
            'description': 'Focus on calorie deficit with high protein intake',
            'daily_calories': 'Target 500 calories below maintenance',
            'macros': 'Protein: 30%, Carbs: 40%, Fats: 30%',
            'meal_ideas': [
                'Breakfast: Egg white omelet with vegetables',
                'Lunch: Grilled chicken salad with light dressing',
                'Dinner: Baked fish with steamed vegetables',
                'Snacks: Greek yogurt, apple slices with almond butter'
            ]
        },
        'muscle_gain': {
            'title': 'Muscle Gain Diet Suggestions',
            'description': 'Focus on calorie surplus with high protein intake',
            'daily_calories': 'Target 300-500 calories above maintenance',
            'macros': 'Protein: 30-35%, Carbs: 45-50%, Fats: 20-25%',
            'meal_ideas': [
                'Breakfast: Protein oatmeal with banana and peanut butter',
                'Lunch: Chicken, rice, and vegetables',
                'Dinner: Steak with sweet potato and broccoli',
                'Snacks: Protein shake, nuts, cottage cheese'
            ]
        },
        'maintenance': {
            'title': 'Maintenance Diet Suggestions',
            'description': 'Focus on balanced nutrition to maintain current weight',
            'daily_calories': 'Target maintenance calories',
            'macros': 'Protein: 25%, Carbs: 50%, Fats: 25%',
            'meal_ideas': [
                'Breakfast: Whole grain toast with avocado and eggs',
                'Lunch: Turkey wrap with vegetables',
                'Dinner: Salmon with quinoa and roasted vegetables',
                'Snacks: Fruit, yogurt, mixed nuts'
            ]
        }
    }
    
    return suggestions.get(goal_type, suggestions['maintenance'])

# Workout Tracker Routes
@app.route('/workout', methods=['GET', 'POST'])
def workout():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    if request.method == 'POST':
        # Get basic workout info
        workout_date = request.form.get('workout_date', datetime.now().strftime('%Y-%m-%d'))
        workout_type = request.form.get('workout_type', 'other')
        notes = request.form.get('notes', '')
        
        # Process exercises data
        exercises = []
        total_duration = 0
        total_calories = 0
        
        # Check if we have exercises data in the form
        form_data = request.form.to_dict(flat=False)
        
        # Extract exercise data from form
        exercise_count = 0
        while f'exercises[{exercise_count}][name]' in form_data:
            exercise = {
                'name': form_data.get(f'exercises[{exercise_count}][name]', [''])[0],
                'sets': int(form_data.get(f'exercises[{exercise_count}][sets]', [0])[0]),
                'reps': int(form_data.get(f'exercises[{exercise_count}][reps]', [0])[0]),
                'duration': int(form_data.get(f'exercises[{exercise_count}][duration]', [0])[0]),
                'calories': int(form_data.get(f'exercises[{exercise_count}][calories]', [0])[0])
            }
            exercises.append(exercise)
            total_duration += exercise['duration']
            total_calories += exercise['calories']
            exercise_count += 1
        
        # Create workout document
        workout_data = {
            'user_id': session['user_id'],
            'workout_type': workout_type,
            'date': workout_date,
            'exercises': exercises,
            'total_duration': total_duration,
            'total_calories': total_calories,
            'notes': notes,
            'created_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        }
        
        mongo.db.workouts.insert_one(workout_data)
        flash('Workout logged successfully!', 'success')
        return redirect(url_for('workout'))
    
    # Get user's goal type for workout suggestions
    user = mongo.db.users.find_one({'_id': ObjectId(session['user_id'])})
    goal_type = user['goal_type']
    
    # Workout suggestions based on goal
    workout_suggestions = get_workout_suggestions(goal_type)
    
    # Get workout history
    workouts = list(mongo.db.workouts.find({'user_id': session['user_id']}).sort('date', -1))
    
    return render_template('workout.html', 
                          user=user,
                          workouts=workouts, 
                          workout_suggestions=workout_suggestions)

def get_workout_suggestions(goal_type):
    suggestions = {
        'weight_loss': {
            'title': 'Weight Loss Workout Suggestions',
            'description': 'Focus on high-intensity cardio and circuit training',
            'weekly_plan': [
                'Monday: 30 min HIIT + 15 min core workout',
                'Tuesday: 45 min cardio (running, cycling, or swimming)',
                'Wednesday: Rest or light activity',
                'Thursday: 30 min circuit training + 20 min cardio',
                'Friday: 45 min cardio + 15 min core workout',
                'Saturday: 60 min full body workout',
                'Sunday: Rest or light activity'
            ]
        },
        'muscle_gain': {
            'title': 'Muscle Gain Workout Suggestions',
            'description': 'Focus on progressive overload with compound exercises',
            'weekly_plan': [
                'Monday: Chest and Triceps (Bench Press, Incline Press, Dips)',
                'Tuesday: Back and Biceps (Deadlifts, Rows, Pull-ups)',
                'Wednesday: Rest or light cardio',
                'Thursday: Legs (Squats, Lunges, Leg Press)',
                'Friday: Shoulders and Arms (Overhead Press, Lateral Raises)',
                'Saturday: Full Body or Lagging Muscle Groups',
                'Sunday: Rest'
            ]
        },
        'maintenance': {
            'title': 'Maintenance Workout Suggestions',
            'description': 'Focus on balanced training with both strength and cardio',
            'weekly_plan': [
                'Monday: Upper Body Strength + 20 min cardio',
                'Tuesday: Lower Body Strength + core workout',
                'Wednesday: Rest or yoga/stretching',
                'Thursday: Full Body Circuit Training',
                'Friday: 30-45 min cardio (moderate intensity)',
                'Saturday: Active recovery (walking, swimming, cycling)',
                'Sunday: Rest'
            ]
        }
    }
    
    return suggestions.get(goal_type, suggestions['maintenance'])

# BMI & Progress Tracker Routes
@app.route('/progress')
def progress():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    # Get user data
    user = mongo.db.users.find_one({'_id': ObjectId(session['user_id'])})
    
    # Calculate BMI
    height_m = user['height'] / 100  # Convert cm to m
    bmi = round(user['weight'] / (height_m * height_m), 2)
    
    # Determine BMI category
    if bmi < 18.5:
        bmi_category = "Underweight"
    elif bmi < 25:
        bmi_category = "Normal"
    elif bmi < 30:
        bmi_category = "Overweight"
    else:
        bmi_category = "Obese"
    
    # Get weight history (assuming we store weight updates)
    weight_history = list(mongo.db.weight_history.find({'user_id': session['user_id']}).sort('date', 1))
    
    # Get workout history for progress tracking
    workout_history = list(mongo.db.workouts.find({'user_id': session['user_id']}).sort('date', 1))
    
    # Prepare data for charts
    weight_dates = [entry.get('date') for entry in weight_history]
    weight_values = [entry.get('weight') for entry in weight_history]
    
    workout_dates = [entry.get('date') for entry in workout_history]
    calories_burned = [entry.get('calories_burned') for entry in workout_history]
    
    return render_template('progress.html',
                          user=user,
                          bmi=bmi,
                          bmi_category=bmi_category,
                          weight_dates=json.dumps(weight_dates),
                          weight_values=json.dumps(weight_values),
                          workout_dates=json.dumps(workout_dates),
                          calories_burned=json.dumps(calories_burned))

@app.route('/update_weight', methods=['POST'])
def update_weight():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    new_weight = float(request.form['weight'])
    
    # Update user's current weight
    mongo.db.users.update_one(
        {'_id': ObjectId(session['user_id'])},
        {'$set': {'weight': new_weight}}
    )
    
    # Add to weight history
    weight_entry = {
        'user_id': session['user_id'],
        'weight': new_weight,
        'date': datetime.now().strftime('%Y-%m-%d')
    }
    
    mongo.db.weight_history.insert_one(weight_entry)
    flash('Weight updated successfully!', 'success')
    return redirect(url_for('progress'))

# Fitness Dashboard Route
@app.route('/fitness_dashboard')
def fitness_dashboard():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    # Get user data
    users = mongo.db.users
    user = users.find_one({'_id': ObjectId(session['user_id'])})
    
    # Calculate BMI
    height_m = user['height'] / 100  # Convert cm to m
    user['bmi'] = round(user['weight'] / (height_m * height_m), 2)
    
    # Get workout and meal data
    workouts = list(mongo.db.workouts.find({'user_id': session['user_id']}).sort('date', -1).limit(5))
    meals = list(mongo.db.meals.find({'user_id': session['user_id']}).sort('date', -1).limit(5))
    
    # Calculate statistics
    today = datetime.now().strftime('%Y-%m-%d')
    today_meals = mongo.db.meals.find({
        'user_id': session['user_id'],
        'date': {'$regex': f'^{today}'}
    })
    
    # Prepare stats dictionary
    stats = {
        'calories_consumed': sum(meal.get('calories', 0) for meal in today_meals),
        'calorie_goal': 2000,  # Default value, could be customized per user
        'workouts_this_week': mongo.db.workouts.count_documents({
            'user_id': session['user_id'],
            'date': {'$gte': (datetime.now() - timedelta(days=7)).strftime('%Y-%m-%d')}
        }),
        'workout_goal': 5,  # Default value
        'goal_progress': 65,  # Default value, could be calculated based on user's progress
        'days_remaining': 30  # Default value
    }
    
    # Mock activities for timeline
    activities = [
        {
            'type': 'workout',
            'title': 'Completed a workout',
            'description': 'Upper body strength training - 45 minutes',
            'time': '2 hours ago'
        },
        {
            'type': 'meal',
            'title': 'Logged breakfast',
            'description': 'Oatmeal with fruits - 320 calories',
            'time': '8 hours ago'
        },
        {
            'type': 'weight',
            'title': 'Updated weight',
            'description': f'New weight: {user["weight"]} kg',
            'time': '1 day ago'
        }
    ]
    
    # Mock reminders
    reminders = [
        {
            'title': 'Evening workout',
            'time': 'Today, 6:00 PM'
        },
        {
            'title': 'Log your dinner',
            'time': 'Today, 8:00 PM'
        },
        {
            'title': 'Weekly weigh-in',
            'time': 'Tomorrow, 8:00 AM'
        }
    ]
    
    return render_template('fitness_dashboard.html', 
                          user=user,
                          stats=stats,
                          activities=activities,
                          reminders=reminders)

# Admin Routes
@app.route('/admin/dashboard')
def admin_dashboard():
    if 'user_id' not in session or session.get('role') != 'admin':
        return redirect(url_for('login'))
    
    # Get all users
    users = list(mongo.db.users.find({'role': 'user'}))
    
    # Get total counts
    total_users = len(users)
    total_workouts = mongo.db.workouts.count_documents({})
    total_meals = mongo.db.meals.count_documents({})
    
    # Get recent registrations
    recent_users = list(mongo.db.users.find({'role': 'user'}).sort('created_at', -1).limit(5))
    
    return render_template('admin/dashboard.html',
                          total_users=total_users,
                          total_workouts=total_workouts,
                          total_meals=total_meals,
                          users=users,
                          recent_users=recent_users)

@app.route('/admin/users')
def admin_users():
    if 'user_id' not in session or session.get('role') != 'admin':
        return redirect(url_for('login'))
    
    users = list(mongo.db.users.find({'role': 'user'}))
    return render_template('admin/users.html', users=users)

@app.route('/admin/toggle_user/<user_id>')
def toggle_user(user_id):
    if 'user_id' not in session or session.get('role') != 'admin':
        return redirect(url_for('login'))
    
    user = mongo.db.users.find_one({'_id': ObjectId(user_id)})
    
    if user:
        current_status = user.get('active', True)
        mongo.db.users.update_one(
            {'_id': ObjectId(user_id)},
            {'$set': {'active': not current_status}}
        )
        
        status_msg = "activated" if not current_status else "deactivated"
        flash(f'User {user["name"]} has been {status_msg}!', 'success')
    
    return redirect(url_for('admin_users'))

@app.route('/admin/statistics')
def admin_statistics():
    if 'user_id' not in session or session.get('role') != 'admin':
        return redirect(url_for('login'))
    
    # Get user statistics by goal type
    users = list(mongo.db.users.find({'role': 'user'}))
    goal_stats = {}
    for user in users:
        goal = user.get('goal_type', 'maintenance')
        if goal in goal_stats:
            goal_stats[goal] += 1
        else:
            goal_stats[goal] = 1
    
    # Get workout statistics
    workouts = list(mongo.db.workouts.find())
    exercise_stats = {}
    for workout in workouts:
        exercise = workout.get('exercise_name', 'Unknown')
        if exercise in exercise_stats:
            exercise_stats[exercise] += 1
        else:
            exercise_stats[exercise] = 1
    
    # Get meal statistics
    meals = list(mongo.db.meals.find())
    meal_stats = {}
    for meal in meals:
        meal_name = meal.get('meal_name', 'Unknown')
        if meal_name in meal_stats:
            meal_stats[meal_name] += 1
        else:
            meal_stats[meal_name] = 1
    
    return render_template('admin/statistics.html',
                          goal_stats=goal_stats,
                          exercise_stats=exercise_stats,
                          meal_stats=meal_stats)

if __name__ == '__main__':
    app.run(debug=True)