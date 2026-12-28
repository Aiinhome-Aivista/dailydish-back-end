from flask import Flask, request, jsonify, send_from_directory, Response
from flask_cors import CORS
from werkzeug.middleware.proxy_fix import ProxyFix
from extensions import limiter, email_or_ip
import os
import re
from urllib.parse import quote
from database.db import get_db_connection
from controller.common_ingredients_controller import get_cuisine_common_items_controller
from controller.save_meal_controller import delete_saved_meal_controller, get_saved_meal_controller, save_meal_controller
from middleware.auth_middleware import token_required, optional_token_required
from controller.register_login_controller import (
    register_controller,
    login_controller,
    check_email_controller,
    google_auth_controller,
    send_password_reset_otp_controller,
    reset_password_controller
)
from controller.recipe_controller import generate_recipe_controller, get_latest_generated_recipes_controller, generate_dish_image_controller, delete_generated_recipe_controller
from controller.doctor_foody_controller import doctor_foody_chat_controller
from controller.save_recipe_controller import delete_saved_recipe_controller, get_saved_recipes_controller, save_menu_controller
from controller.get_recipe_details_controller import get_recipe_details_controller, update_recipe_servings_controller 
from controller.community_controller import (
    get_rejected_posts_controller,
    get_user_community_posts_controller,
    share_to_community_controller,
    get_community_feed_controller,
    get_pending_posts_controller,
    approve_post_controller,
    reject_post_controller,
    edit_post_controller,
    delete_post_controller,
    get_upload_root
)
from services.captcha_service import generate_captcha
from controller.admin_register_login_controller import admin_login_controller
from middleware.admin_auth_middleware import admin_token_required
from controller.llm_config_controller import (
    get_llm_configs_controller,
    create_llm_config_controller,
    update_llm_config_controller,
    set_active_llm_config_controller,
    delete_llm_config_controller,
    test_llm_connection_controller,
    get_llm_scenarios_controller,
    update_llm_scenarios_controller
)

app = Flask(__name__)
CORS(app, resources={r"/*": {"origins": "*"}})

# Behind a reverse proxy the real client IP is in X-Forwarded-For; trust only N hops.
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=int(os.getenv("TRUSTED_PROXY_COUNT", "1")), x_proto=1, x_host=1)
limiter.init_app(app)


@app.errorhandler(429)
def rate_limited(_err):
    return jsonify({
        "status": "error",
        "message": "Too many requests. Please wait a moment and try again.",
    }), 429

@app.route('/')
def home():
    return "Welcome to the Recipe Generator API!"

@app.route('/health', methods=['GET'])
def health_check():
    db_status = "disconnected"
    conn = get_db_connection()
    if conn:
        try:
            cursor = conn.cursor()
            cursor.execute("SELECT 1")
            cursor.fetchone()
            cursor.close()
            db_status = "connected"
        except Exception:
            db_status = "error"
        finally:
            if conn.is_connected():
                conn.close()

    status_code = 200 if db_status == "connected" else 503
    return jsonify({
        "status": "ok" if db_status == "connected" else "degraded",
        "service": "DailyDish-Backend",
        "database": db_status,
    }), status_code

@app.route('/uploads/<path:filename>', methods=['GET'])
def serve_uploaded_file(filename):
    return send_from_directory(get_upload_root(), filename)

@app.route('/sitemap-blog.xml', methods=['GET'])
def sitemap_blog():
    site_origin = (os.getenv("SITE_ORIGIN") or "https://mydishwizard.com").strip().rstrip("/")
    urls_xml = []
    conn = get_db_connection()
    if conn:
        try:
            cursor = conn.cursor(dictionary=True)
            cursor.execute(
                """
                SELECT sm.menu_name, cp.created_at
                  FROM community_posts cp
                  JOIN saved_meals sm ON sm.id = cp.meal_id
                 WHERE cp.status = 'approved'
                 ORDER BY cp.created_at DESC
                """
            )
            rows = cursor.fetchall()
            cursor.close()
            for row in rows:
                menu_name = (row.get("menu_name") or "").strip().lower()
                if not menu_name:
                    continue
                slug = quote(re.sub(r"\s+", "-", menu_name))
                lastmod = row["created_at"].strftime("%Y-%m-%d") if row.get("created_at") else ""
                lastmod_tag = f"<lastmod>{lastmod}</lastmod>" if lastmod else ""
                urls_xml.append(
                    f"  <url><loc>{site_origin}/blog/{slug}</loc>{lastmod_tag}<changefreq>weekly</changefreq><priority>0.8</priority></url>"
                )
        except Exception as e:
            print(f"Sitemap blog error: {e}")
        finally:
            if conn.is_connected():
                conn.close()

    xml_body = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "\n".join(urls_xml)
        + "\n</urlset>\n"
    )
    return Response(xml_body, mimetype="application/xml")

@app.route('/register', methods=['POST'])
@limiter.limit("10 per hour")
def register():
    data = request.get_json()
    response, status_code = register_controller(data)
    return jsonify(response), status_code

@app.route('/check-email', methods=['GET'])
@limiter.limit("30 per minute")
def check_email():
    email = request.args.get('email', '')
    response, status_code = check_email_controller(email)
    return jsonify(response), status_code

@app.route('/login', methods=['POST'])
@limiter.limit("10 per minute")
@limiter.limit("10 per hour", key_func=email_or_ip)
def login():
    data = request.get_json()
    response, status_code = login_controller(data)
    return jsonify(response), status_code

@app.route('/google-auth', methods=['POST'])
@limiter.limit("20 per minute")
def google_auth():
    data = request.get_json() or {}
    response, status_code = google_auth_controller(data)
    return jsonify(response), status_code

@app.route('/forgot-password/send-otp', methods=['POST'])
@limiter.limit("5 per 10 minutes")
@limiter.limit("3 per hour", key_func=email_or_ip)
def forgot_password_send_otp():
    data = request.get_json() or {}
    response, status_code = send_password_reset_otp_controller(data)
    return jsonify(response), status_code

@app.route('/forgot-password/reset', methods=['POST'])
@limiter.limit("10 per 10 minutes")
@limiter.limit("10 per hour", key_func=email_or_ip)
def forgot_password_reset():
    data = request.get_json() or {}
    response, status_code = reset_password_controller(data)
    return jsonify(response), status_code

@app.route('/generate-recipe', methods=['POST'])
@limiter.limit("20 per minute")
@limiter.limit("200 per day")
@optional_token_required
def get_recipe(current_user_id):
    data = request.get_json()
    response, status_code = generate_recipe_controller(current_user_id, data)
    return jsonify(response), status_code

@app.route('/get-latest-generated-recipes', methods=['GET'])
@token_required
def get_latest_generated_recipes(current_user_id):
    response, status_code = get_latest_generated_recipes_controller(current_user_id)
    return jsonify(response), status_code

@app.route('/generate-dish-image', methods=['POST'])
@limiter.limit("20 per minute")
@limiter.limit("200 per day")
@optional_token_required
def generate_dish_image(current_user_id):
    data = request.get_json(force=True, silent=True) or {}
    response, status_code = generate_dish_image_controller(current_user_id, data)
    return jsonify(response), status_code

@app.route('/delete-generated-recipe', methods=['POST'])
@token_required
def delete_generated_recipe(current_user_id):
    data = request.get_json(force=True, silent=True) or {}
    response, status_code = delete_generated_recipe_controller(current_user_id, data)
    return jsonify(response), status_code

@app.route('/cuisine-essentials', methods=['POST'])
@limiter.limit("30 per minute")
@token_required
def get_cuisine_essentials(current_user_id):
    data = request.get_json()
    response, status_code = get_cuisine_common_items_controller(current_user_id, data)
    return jsonify(response), status_code

@app.route('/generate-recipe-details', methods=['POST'])
@limiter.limit("30 per minute")
@limiter.limit("300 per day")
@optional_token_required
def get_recipe_details(current_user_id):
    data = request.get_json()
    response, status_code = get_recipe_details_controller(current_user_id, data)
    return jsonify(response), status_code

@app.route('/recipe/update-servings', methods=['POST'])
@limiter.limit("30 per minute")
@optional_token_required
def update_servings(current_user_id):
    data = request.get_json()
    response, status_code = update_recipe_servings_controller(current_user_id, data)
    return jsonify(response), status_code

@app.route('/save-menu', methods=['POST'])
@token_required
def save_recipe(current_user_id):
    data = request.get_json()
    result, status_code = save_menu_controller(current_user_id, data)
    return jsonify(result), status_code

@app.route('/get-save-menu', methods=['GET'])
@token_required
def get_saved_recipes(current_user_id):
    response_data, status_code = get_saved_recipes_controller(current_user_id)
    return jsonify(response_data), status_code
    
@app.route('/delete-saved-recipe', methods=['POST'])
@token_required
def delete_recipe(current_user_id):
    data = request.get_json()
    result, status_code = delete_saved_recipe_controller(current_user_id, data)
    return jsonify(result), status_code    
    
@app.route('/save-meal', methods=['POST'])
@token_required
def save_meal(current_user_id):
    data = request.get_json()
    result, status_code = save_meal_controller(current_user_id, data)
    return jsonify(result), status_code

@app.route('/get-save-meal', methods=['GET'])
@token_required
def get_saved_meal(current_user_id):
    response_data, status_code = get_saved_meal_controller(current_user_id)
    return jsonify(response_data), status_code

@app.route('/delete-saved-meal', methods=['POST'])
@token_required
def delete_meal(current_user_id):
    data = request.get_json()
    result, status_code = delete_saved_meal_controller(current_user_id, data)
    return jsonify(result), status_code

@app.route('/doctor-foody/chat', methods=['POST'])
@limiter.limit("30 per minute")
@limiter.limit("300 per day")
def chat_endpoint():
    try:
        data = request.json
        user_id = data.get('user_id', 'guest_123')
        response, status_code = doctor_foody_chat_controller(user_id, data)
        
        return jsonify(response), status_code

    except Exception as e:
        return jsonify({
            "status": "error",
            "message": f"Server Error: {str(e)}"
        }), 500
    
@app.route('/share-to-community', methods=['POST'])
@limiter.limit("20 per hour")
@token_required
def share_meal(current_user_id):
    data = request.form.to_dict()
    image = request.files.get('image') 
    response, status_code = share_to_community_controller(current_user_id, data, image)
    return jsonify(response), status_code

@app.route('/get-community-feed', methods=['GET'])
def get_community_feed():
    response, status_code = get_community_feed_controller()
    return jsonify(response), status_code

@app.route("/captcha", methods=["GET"])
@limiter.limit("30 per minute")
def get_captcha():
    captcha_id, captcha_image = generate_captcha()

    # The answer is never returned - only the image and a signed, expiring token.
    response = jsonify({
        "status": "success",
        "captcha_id": captcha_id,
        "captcha_image": captcha_image,
    })
    response.headers["Cache-Control"] = "no-store"
    return response

# NOTE: public /admin/register was removed. Create admins with: python scripts/create_admin.py

@app.route('/admin/login', methods=['POST'])
@limiter.limit("5 per minute")
@limiter.limit("20 per hour")
def admin_login():
    data = request.get_json()
    response, status_code = admin_login_controller(data)
    return jsonify(response), status_code

@app.route('/community/edit-post', methods=['POST'])
@token_required
def edit_post(current_user_id):
    data = request.form.to_dict()
    post_id = data.get("post_id")
    image = request.files.get("image")
    response, status_code = edit_post_controller(current_user_id, post_id, data, image)
    return jsonify(response), status_code

@app.route('/community/delete-post', methods=['POST'])
@token_required
def delete_post(current_user_id):
    data = request.get_json()
    post_id = data.get("post_id")
    response, status_code = delete_post_controller(post_id, user_id=current_user_id)
    return jsonify(response), status_code

@app.route('/admin/community/pending', methods=['GET'])
@admin_token_required
def get_pending_posts(current_admin_id):
    response, status_code = get_pending_posts_controller()
    return jsonify(response), status_code

@app.route('/admin/community/approve', methods=['POST'])
@admin_token_required
def approve_post(current_admin_id):
    data = request.get_json()
    post_id = data.get("post_id")
    response, status_code = approve_post_controller(post_id)
    return jsonify(response), status_code

@app.route('/admin/community/reject', methods=['POST'])
@admin_token_required
def reject_post(current_admin_id):
    data = request.get_json()
    post_id = data.get("post_id")
    reason = data.get("reason")
    response, status_code = reject_post_controller(post_id, reason)
    return jsonify(response), status_code

@app.route('/admin/community/delete', methods=['POST'])
@admin_token_required
def admin_delete_post(current_admin_id):
    data = request.get_json()
    post_id = data.get("post_id")
    response, status_code = delete_post_controller(post_id, is_admin=True)
    return jsonify(response), status_code

@app.route('/admin/community/rejected', methods=['GET'])
@admin_token_required
def get_rejected_posts(current_admin_id):
    response, status_code = get_rejected_posts_controller()
    return jsonify(response), status_code

@app.route('/community/my-posts', methods=['GET'])
@token_required
def get_my_posts(current_user_id):
    response, status_code = get_user_community_posts_controller(current_user_id)
    return jsonify(response), status_code

# --- Admin Dynamic LLM Configuration Endpoints ---

@app.route('/admin/llm-config', methods=['GET'])
@admin_token_required
def admin_get_llm_configs(current_admin_id):
    response, status_code = get_llm_configs_controller()
    return jsonify(response), status_code

@app.route('/admin/llm-config', methods=['POST'])
@admin_token_required
def admin_create_llm_config(current_admin_id):
    data = request.get_json(force=True, silent=True) or {}
    response, status_code = create_llm_config_controller(data)
    return jsonify(response), status_code

@app.route('/admin/llm-config/<int:config_id>', methods=['PUT'])
@admin_token_required
def admin_update_llm_config(current_admin_id, config_id):
    data = request.get_json(force=True, silent=True) or {}
    response, status_code = update_llm_config_controller(config_id, data)
    return jsonify(response), status_code

@app.route('/admin/llm-config/<int:config_id>', methods=['DELETE'])
@admin_token_required
def admin_delete_llm_config(current_admin_id, config_id):
    response, status_code = delete_llm_config_controller(config_id)
    return jsonify(response), status_code

@app.route('/admin/llm-config/<int:config_id>/activate', methods=['POST'])
@admin_token_required
def admin_activate_llm_config(current_admin_id, config_id):
    response, status_code = set_active_llm_config_controller(config_id)
    return jsonify(response), status_code

@app.route('/admin/llm-config/<int:config_id>/test', methods=['POST'])
@admin_token_required
def admin_test_llm_config(current_admin_id, config_id):
    response, status_code = test_llm_connection_controller(config_id)
    return jsonify(response), status_code

@app.route('/admin/llm-scenarios', methods=['GET'])
@admin_token_required
def admin_get_llm_scenarios(current_admin_id):
    response, status_code = get_llm_scenarios_controller()
    return jsonify(response), status_code

@app.route('/admin/llm-scenarios', methods=['PUT'])
@admin_token_required
def admin_update_llm_scenarios(current_admin_id):
    data = request.get_json(force=True, silent=True) or {}
    response, status_code = update_llm_scenarios_controller(data)
    return jsonify(response), status_code

if __name__ == '__main__':
    app.run(debug=False, host="0.0.0.0", port=5014)