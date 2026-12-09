import json
import mysql.connector
from database.db import get_db_connection 

def _extract_generated_full_details(conn, user_id, menu_name):
    """Look up full_details from latest generated_recipes row if already cached."""
    try:
        cur = conn.cursor(dictionary=True)
        cur.callproc('sp_get_cached_recipe_details', (user_id, menu_name))
        row = None
        for result in cur.stored_results():
            row = result.fetchone()
            if row:
                break
        cur.close()
        if not row:
            return None
        for raw in (row.get('saved_meal_details'), row.get('saved_recipe_details')):
            if raw:
                return raw if isinstance(raw, str) else json.dumps(raw)
        gen_raw = row.get('generated_list')
        if gen_raw:
            gen_list = json.loads(gen_raw) if isinstance(gen_raw, str) else gen_raw
            target = menu_name.strip().lower()
            for item in gen_list or []:
                if isinstance(item, dict) and (item.get('menu_name') or '').strip().lower() == target:
                    if isinstance(item.get('full_details'), dict):
                        return json.dumps(item['full_details'])
    except Exception:
        pass
    return None


def _normalize_image_path(url) -> str:
    if not url or not isinstance(url, str):
        return ""
    clean = url.strip()
    if clean.startswith('/assets/') or clean.startswith('/src/assets/'):
        return ""
    if '/uploads/' in clean:
        return "uploads/" + clean.split('/uploads/', 1)[1].lstrip('/')
    return clean


def save_menu_controller(user_id, data):
    menu_name = data.get('menu_name').strip() if data.get('menu_name') else None
    image_url = _normalize_image_path(data.get('image_url'))

    if not menu_name:
        return {"status": "error", "message": "Menu name is required."}, 400

    conn = get_db_connection()
    if not conn:
        return {"status": "error", "message": "Database connection failed."}, 500

    try:
        full_details = data.get('full_details')
        if isinstance(full_details, dict):
            full_details = json.dumps(full_details)
        elif not full_details:
            full_details = _extract_generated_full_details(conn, user_id, menu_name)

        cursor = conn.cursor(dictionary=True)
        cursor.callproc(
            'sp_save_user_recipe',
            (
                user_id,
                menu_name,
                image_url,
                data.get('description'),
                data.get('cooking_time'),
                full_details,
            ),
        )
        conn.commit()
        return {"status": "success", "message": "Recipe saved successfully!"}, 200

    except mysql.connector.Error as err:
        if err.errno == 1062:
            return {"status": "error", "message": "This recipe is already in your saved list!"}, 409
        if err.errno == 1644 and "NO_BASE_QUERY" in str(err):
            return {"status": "error", "message": "Please generate a recipe first."}, 404
        return {"status": "error", "message": f"Database error: {str(err)}"}, 500
    
    except Exception as e:
        return {"status": "error", "message": f"Server error: {str(e)}"}, 500
    
    finally:
        if 'cursor' in locals() and cursor: cursor.close()
        if 'conn' in locals() and conn: conn.close()
        
def get_saved_recipes_controller(user_id):
    """
    User ID er basis-e sob saved recipes fetch korar controller.
    """
    conn = get_db_connection()
    if not conn:
        return {"status": "error", "message": "Database connection failed."}, 500

    try:
        cursor = conn.cursor(dictionary=True)
        cursor.callproc('sp_get_saved_recipes_with_images', (user_id,))
        recipes = []
        for result in cursor.stored_results():
            recipes = result.fetchall()
            break

        if not recipes:
            return {
                "status": "success",
                "message": "No saved recipes found.",
                "data": []
            }, 200

        for recipe in recipes:
            if isinstance(recipe.get('ingredients'), str):
                recipe['ingredients'] = json.loads(recipe['ingredients'])

            if isinstance(recipe.get('full_details'), str) and recipe['full_details']:
                try:
                    recipe['full_details'] = json.loads(recipe['full_details'])
                except Exception:
                    pass

            if recipe.get('saved_at'):
                recipe['saved_at'] = recipe['saved_at'].strftime('%Y-%m-%d %H:%M:%S')

        return {
            "status": "success", 
            "data": recipes
        }, 200

    except mysql.connector.Error as err:
        return {"status": "error", "message": f"Database error: {str(err)}"}, 500
    
    except Exception as e:
        return {"status": "error", "message": f"Server error: {str(e)}"}, 500
    
    finally:
        if 'cursor' in locals() and cursor: cursor.close()
        if 'conn' in locals() and conn: conn.close()
        
def delete_saved_recipe_controller(user_id, data):
    """
    user_id এবং menu_name এর ওপর ভিত্তি করে সেভ করা রেসিপি ডিলিট করার কন্ট্রোলার।
    """
    menu_name = data.get('menu_name')

    if not menu_name:
        return {"status": "error", "message": "Menu name is required to delete."}, 400

    conn = get_db_connection()
    if not conn:
        return {"status": "error", "message": "Database connection failed."}, 500

    try:
        cursor = conn.cursor()

        # রেসিপিটি ডিলিট করার SQL
        delete_sql = "DELETE FROM saved_recipes WHERE user_id = %s AND menu_name = %s"
        cursor.execute(delete_sql, (user_id, menu_name))
        
        # কতগুলো রো ডিলিট হয়েছে তা চেক করা (rowcount)
        if cursor.rowcount == 0:
            return {"status": "error", "message": "Recipe not found in your saved list."}, 404

        conn.commit()
        return {
            "status": "success", 
            "message": f"'{menu_name}' has been removed from your saved recipes."
        }, 200

    except mysql.connector.Error as err:
        return {"status": "error", "message": f"Database error: {str(err)}"}, 500
    
    except Exception as e:
        return {"status": "error", "message": f"Server error: {str(e)}"}, 500
    
    finally:
        if 'cursor' in locals() and cursor: cursor.close()
        if 'conn' in locals() and conn: conn.close()