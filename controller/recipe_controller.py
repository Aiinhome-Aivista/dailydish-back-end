import datetime
import hashlib
import random
import requests
import os
import json
import re
from concurrent.futures import ThreadPoolExecutor
from services.llm_service import call_llm
import base64
from functools import lru_cache
from database.db import get_db_connection 

# ============================================================================
# INGREDIENT VALIDATOR CLASS - ENHANCED WITH MORE FOODS
# ============================================================================
class IngredientValidator:
    """
    Production-ready ingredient validator using USDA FoodData Central API
    - Fixed API endpoint and parameters
    - Strict validation
    - Performance caching
    - EXPANDED fallback list with Bengali/Asian ingredients
    """
    
    def __init__(self):
        self.usda_key = os.getenv("USDA_API_KEY")
        self.cache = {}
        
        # Condiment keywords
        self.condiment_keywords = [
            'spices', 'seasonings', 'salt', 'oil', 'condiments', 
            'sauces', 'vinegar', 'pepper', 'herbs', 'baking'
        ]
        
        # EXPANDED fallback list - includes Bengali/Asian ingredients
        self.common_foods = {
            # Proteins
            'chicken', 'rice', 'fish', 'beef', 'pork', 'lamb', 'egg', 'shrimp',
            'salmon', 'tuna', 'prawns', 'crab', 'lobster', 'duck', 'turkey',
            
            # Bengali/Asian Fish
            'katla', 'rui', 'rohu', 'hilsa', 'ilish', 'pomfret', 'bhetki',
            'magur', 'tengra', 'pabda', 'chingri', 'bagda',
            
            # Vegetables
            'potato', 'tomato', 'onion', 'garlic', 'carrot', 'beans', 'lentils',
            'spinach', 'cabbage', 'broccoli', 'mushroom', 'corn', 'peas',
            'cauliflower', 'eggplant', 'brinjal', 'okra', 'cucumber', 'lettuce',
            'bell pepper', 'capsicum', 'ginger', 'chili', 'celery', 'radish',
            'turnip', 'beetroot', 'pumpkin', 'zucchini', 'squash', 'kale',
            
            # Bengali/Asian Vegetables
            'begun', 'lau', 'kumro', 'potol', 'jhinge', 'dharosh', 'sheem',
            'barbati', 'data', 'chichinga', 'uchche', 'korola',
            
            # Dairy
            'milk', 'cheese', 'butter', 'yogurt', 'cream', 'paneer', 'panner',
            'curd', 'ghee', 'tofu',
            
            # Grains & Staples
            'pasta', 'noodles', 'bread', 'flour', 'sugar', 'dal', 'moong',
            'masoor', 'chana', 'toor', 'urad', 'chickpeas',
            
            # Fruits
            'apple', 'banana', 'orange', 'mango', 'pineapple', 'grapes',
            'strawberry', 'watermelon', 'papaya', 'lemon', 'lime',
            
            # Meat variants
            'mutton', 'goat', 'venison', 'quail'
        }
        
        # EXPANDED condiments - includes spices with underscores/hyphens
        self.common_condiments = {
            # Basic
            'salt', 'pepper', 'oil', 'vinegar', 'water', 'soy sauce',
            
            # Oils
            'olive oil', 'vegetable oil', 'sesame oil', 'mustard oil',
            'coconut oil', 'sunflower oil', 'canola oil',
            
            # Spices (with variants)
            'black pepper', 'black_pepper', 'white pepper', 'white_pepper',
            'red pepper', 'red_pepper', 'cayenne', 'cayenne_pepper',
            'turmeric', 'cumin', 'coriander', 'cardamom', 'cinnamon',
            'clove', 'cloves', 'bay leaf', 'bay_leaf', 'star anise', 'star_anise',
            'fennel', 'fenugreek', 'mustard seeds', 'mustard_seeds',
            'curry leaves', 'curry_leaves', 'dried chili', 'dried_chili',
            
            # Garam masala components
            'garam masala', 'garam_masala', 'chaat masala', 'chaat_masala',
            'tandoori masala', 'tandoori_masala', 'biryani masala', 'biryani_masala',
            
            # Herbs
            'basil', 'parsley', 'mint', 'coriander leaves', 'cilantro',
            'thyme', 'rosemary', 'oregano', 'dill', 'sage',
            
            # Sauces & Pastes
            'tomato paste', 'tomato_paste', 'ginger paste', 'ginger_paste',
            'garlic paste', 'garlic_paste', 'chili sauce', 'chili_sauce',
            'oyster sauce', 'oyster_sauce', 'fish sauce', 'fish_sauce',
            'hoisin sauce', 'hoisin_sauce', 'sriracha', 'ketchup', 'mayo',
            
            # Other
            'sugar', 'honey', 'jaggery', 'tamarind', 'coconut milk', 'coconut_milk'
        }
    
    @lru_cache(maxsize=1000)
    def is_valid_ingredient(self, ingredient_name):
        """Validate ingredient"""
        ingredient_name = ingredient_name.strip().lower()
        
        # Normalize underscores/hyphens to spaces for matching
        normalized_name = ingredient_name.replace('_', ' ').replace('-', ' ')
        
        # Cache check
        if ingredient_name in self.cache:
            return self.cache[ingredient_name]
        
        # Empty check
        if not ingredient_name or len(ingredient_name) < 2:
            return {"valid": False, "is_condiment": False, "source": "pre-check"}
        
        # Try USDA API
        if self.usda_key:
            result = self._check_usda(normalized_name)
            if result['checked']:
                self.cache[ingredient_name] = result
                return result
        
        # Fallback to common foods (strict mode)
        print(f"  Using fallback validation for: {ingredient_name}")
        result = self._check_common_foods(normalized_name)
        self.cache[ingredient_name] = result
        return result
    
    def _check_usda(self, ingredient_name):
        """
        Check USDA API - FIXED version
        API Docs: https://fdc.nal.usda.gov/api-guide.html
        """
        try:
            # CORRECT USDA API endpoint
            url = "https://api.nal.usda.gov/fdc/v1/foods/search"
            
            # Simplified params
            params = {
                "query": ingredient_name,
                "pageSize": 5,
                "api_key": self.usda_key
            }
            
            headers = {
                "Content-Type": "application/json"
            }
            
            response = requests.get(url, params=params, headers=headers, timeout=700)
            
            # Debug info
            print(f" USDA API Status: {response.status_code} for '{ingredient_name}'")
            
            if response.status_code == 200:
                data = response.json()
                
                if data.get('foods') and len(data['foods']) > 0:
                    # Check for good matches
                    for food in data['foods']:
                        food_desc = food.get('description', '').lower()
                        
                        # Fuzzy matching
                        if (ingredient_name in food_desc or 
                            food_desc.startswith(ingredient_name[:3]) or
                            self._similarity_check(ingredient_name, food_desc)):
                            
                            category = food.get('foodCategory', '').lower()
                            is_condiment = any(kw in category for kw in self.condiment_keywords)
                            
                            print(f" USDA Match: '{ingredient_name}' → '{food_desc}'")
                            return {
                                "valid": True,
                                "is_condiment": is_condiment,
                                "matched_name": food_desc,
                                "category": category,
                                "checked": True,
                                "source": "USDA"
                            }
                    
                    # Results found in USDA but no close description match -> try fallback list
                    print(f"  USDA: '{ingredient_name}' - results found but no close match - trying fallback")
                    return {"checked": False}
                
                # No results - DON'T reject immediately, let fallback handle it
                print(f"  USDA: No results for '{ingredient_name}' - trying fallback")
                return {"checked": False}
            
            elif response.status_code == 400:
                print(f" USDA 400 Error - trying fallback")
                return {"checked": False}
            
            elif response.status_code == 403:
                print(" USDA API Key Invalid or Expired")
                return {"checked": False}
            
            else:
                print(f"  USDA returned {response.status_code}")
                return {"checked": False}
                
        except requests.exceptions.Timeout:
            print("  USDA API Timeout")
            return {"checked": False}
        
        except Exception as e:
            print(f"  USDA Error: {str(e)}")
            return {"checked": False}
    
    def _similarity_check(self, str1, str2):
        """Simple similarity check"""
        str1_words = set(str1.split())
        str2_words = set(str2.split())
        
        # Check if any word matches
        return len(str1_words & str2_words) > 0
    
    def _check_common_foods(self, ingredient_name):
        """Fallback validation using expanded common foods list"""
        # Direct match
        if ingredient_name in self.common_foods:
            print(f" Fallback: '{ingredient_name}' is a known food")
            return {
                "valid": True,
                "is_condiment": False,
                "checked": True,
                "source": "fallback-common"
            }
        
        # Check if it's a condiment
        if ingredient_name in self.common_condiments:
            print(f" Fallback: '{ingredient_name}' is a condiment")
            return {
                "valid": True,
                "is_condiment": True,
                "checked": True,
                "source": "fallback-condiment"
            }
        
        # Partial match check (e.g., "chicken breast" matches "chicken")
        for known_food in self.common_foods:
            if known_food in ingredient_name or ingredient_name in known_food:
                print(f" Fallback: '{ingredient_name}' partially matches '{known_food}'")
                return {
                    "valid": True,
                    "is_condiment": False,
                    "checked": True,
                    "source": "fallback-partial"
                }
        
        # Check condiments with partial match
        for condiment in self.common_condiments:
            if condiment in ingredient_name or ingredient_name in condiment:
                print(f" Fallback: '{ingredient_name}' partially matches condiment '{condiment}'")
                return {
                    "valid": True,
                    "is_condiment": True,
                    "checked": True,
                    "source": "fallback-condiment-partial"
                }
        
        # Not found anywhere
        print(f" Fallback: '{ingredient_name}' is NOT a recognized food")
        return {
            "valid": False,
            "is_condiment": False,
            "checked": True,
            "source": "fallback-invalid"
        }
    
    def validate_recipe_ingredients(self, ingredients):
        """Validate all ingredients"""
        if not ingredients or len(ingredients) == 0:
            return False, "No ingredients provided"
        
        invalid_items = []
        has_main_ingredient = False
        
        for item in ingredients:
            ingredient_name = item.get('name', '').strip()
            
            if not ingredient_name:
                continue
            
            result = self.is_valid_ingredient(ingredient_name)
            
            if not result['valid']:
                invalid_items.append(ingredient_name)
            elif not result.get('is_condiment', False):
                has_main_ingredient = True
        
        # Check invalid
        if invalid_items:
            return False, f"These items are not recognized as food ingredients: {', '.join(invalid_items)}"
        
        # Check condiments only
        if not has_main_ingredient:
            return False, "Please add at least one main ingredient (vegetables, meat, grains, dairy, fruits, etc.)"
        
        print(f" Validation passed: {len(ingredients)} ingredients OK")
        return True, None

# ============================================================================
# GEMINI-POWERED IMAGE GENERATION HELPER
# ============================================================================
def _get_recipe_upload_dir() -> str:
    raw_dir = (os.getenv("UPLOAD_DIR") or "static/uploads").strip()
    if not os.path.isabs(raw_dir):
        base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        raw_dir = os.path.join(base_dir, raw_dir)
    recipes_dir = os.path.join(raw_dir, "recipes")
    os.makedirs(recipes_dir, exist_ok=True)
    return recipes_dir


def _build_image_url(encoded_prompt: str) -> str:
    base_url = os.getenv("IMAGE_GENERATION_BASE_URL", "").strip().rstrip("/")
    if not base_url:
        raise ValueError("IMAGE_GENERATION_BASE_URL is not set in .env")
    return f"{base_url}/{encoded_prompt}?width=800&height=600&nologo=true"


def _download_and_cache_image(image_url: str, menu_name: str) -> str:
    """Download generated image, verify it is a valid image, cache in uploads/recipes, or return '' on failure."""
    if not image_url:
        return ""
    slug = hashlib.sha256(menu_name.strip().lower().encode("utf-8")).hexdigest()[:16]
    filename = f"{slug}.jpg"
    recipes_dir = _get_recipe_upload_dir()
    file_path = os.path.join(recipes_dir, filename)

    if os.path.exists(file_path) and os.path.getsize(file_path) > 5000:
        return f"uploads/recipes/{filename}"

    try:
        resp = requests.get(image_url, timeout=18)
        content_type = (resp.headers.get("content-type") or "").lower()
        if resp.status_code != 200 or not content_type.startswith("image/") or len(resp.content) < 5000:
            print(f" Image fetch failed/rate-limited ({resp.status_code}, {content_type}), falling back to default")
            return ""
        # Reject known error/rate-limit headers if present
        if resp.headers.get("x-error") or resp.headers.get("retry-after"):
            print(" Image API returned rate-limit header, falling back to default")
            return ""

        with open(file_path, "wb") as f:
            f.write(resp.content)
        return f"uploads/recipes/{filename}"
    except Exception as fetch_err:
        print(f" Image download error: {fetch_err}, falling back to default")
        return ""


def generate_image_with_gemini(menu_name):
    """
    Generate recipe image using configured LLM (image_prompt scenario) to create detailed prompt,
    then fetch & cache via IMAGE_GENERATION_BASE_URL, returning '' on failure so frontend uses default image.
    """
    slug = hashlib.sha256(menu_name.strip().lower().encode("utf-8")).hexdigest()[:16]
    cached_path = os.path.join(_get_recipe_upload_dir(), f"{slug}.jpg")
    if os.path.exists(cached_path) and os.path.getsize(cached_path) > 5000:
        return f"uploads/recipes/{slug}.jpg"

    try:
        prompt_text = f"""Create a detailed, professional image prompt for food photography of "{menu_name}".

Requirements:
- Describe the dish's appearance, colors, textures
- Mention plating style and garnishing
- Specify lighting (natural, warm, etc.)
- Include camera angle (top view, 45-degree, close-up)
- Keep it under 150 characters for image generation API

Return ONLY the prompt text, nothing else."""

        print(f" Generating detailed prompt for: {menu_name}")
        generated_prompt = call_llm(
            prompt_text,
            json_mode=False,
            temperature=0.7,
            max_tokens=200,
            scenario="image_prompt"
        )

        if generated_prompt:
            clean_prompt = generated_prompt.replace('\n', ' ').replace('"', '').strip()
            if len(clean_prompt) > 150:
                clean_prompt = clean_prompt[:147] + "..."

            encoded_prompt = requests.utils.quote(clean_prompt)
            image_url = _build_image_url(encoded_prompt)
            print(f" ✓ Generated prompt: {clean_prompt[:80]}...")
            return _download_and_cache_image(image_url, menu_name)

        # Fallback if prompt generation returns empty
        print(" Prompt generation failed, using simple method")
        clean_name = "".join(char for char in menu_name if char.isalnum() or char.isspace())
        search_query = clean_name.replace(" ", ",")
        return _download_and_cache_image(_build_image_url(f"{search_query}%20food%20realistic"), menu_name)

    except Exception as e:
        print(f" Image prompt error: {str(e)}, using fallback")
        try:
            clean_name = "".join(char for char in menu_name if char.isalnum() or char.isspace())
            search_query = clean_name.replace(" ", ",")
            return _download_and_cache_image(_build_image_url(f"{search_query}%20food%20realistic"), menu_name)
        except Exception:
            return ""

# ============================================================================
# MAIN RECIPE CONTROLLER - IMPROVED JSON PARSING & PROMPT
# ============================================================================

validator = IngredientValidator()

def generate_recipe_controller(user_id, data):
    """Enhanced recipe controller with validation and robust JSON parsing"""
    
    ingredients = data.get('ingredients')
    cuisine = data.get('cuisine_preference')
    people = data.get('number_of_people')
    cooking_time = data.get('cooking_time')
    preference = data.get('cooking_preference')
    preferred_dish = (data.get('preferred_dish') or '').strip()

    # Basic validation
    if not all([ingredients, cuisine, people, cooking_time, preference]):
        return {"status": "error", "message": "Required fields are missing."}, 400

    # INGREDIENT VALIDATION
    print(f" Validating {len(ingredients)} ingredients...")
    is_valid, error_message = validator.validate_recipe_ingredients(ingredients)
    
    if not is_valid:
        print(f" Validation failed: {error_message}")
        return {
            "status": "error", 
            "message": error_message,
            "error_type": "invalid_ingredients"
        }, 400

    items_list = ", ".join([f"{i['name']} ({i['qty']})" for i in ingredients])
    ingredients_json = json.dumps(ingredients, sort_keys=True, separators=(',', ':'))

    conn = get_db_connection() if user_id else None
    if conn:
        try:
            cursor = conn.cursor()
            check_sql = "SELECT id FROM user_queries WHERE user_id = %s"
            cursor.execute(check_sql, (user_id,))
            existing_record = cursor.fetchone()
            
            cursor.fetchall()

            if existing_record:
                update_sql = """
                    UPDATE user_queries 
                    SET ingredients = %s, cuisine_preference = %s, number_of_people = %s, 
                        cooking_time = %s, cooking_preference = %s, created_at = CURRENT_TIMESTAMP 
                    WHERE id = %s
                """
                cursor.execute(update_sql, (ingredients_json, cuisine, people, cooking_time, preference, existing_record[0]))
            else:
                insert_sql = """
                    INSERT INTO user_queries 
                    (user_id, ingredients, cuisine_preference, number_of_people, cooking_time, cooking_preference) 
                    VALUES (%s, %s, %s, %s, %s, %s)
                """
                cursor.execute(insert_sql, (user_id, ingredients_json, cuisine, people, cooking_time, preference))
            
            conn.commit()
            cursor.close()
        except Exception as db_err:
            print(f"Database Error (user_queries): {str(db_err)}")

    # Generate 1-3 recipes
    dynamic_limit = random.randint(1, 3)
    
    # SUPER STRICT PROMPT - Force array output
    prompt = f"""
Create EXACTLY {dynamic_limit} different recipes using ONLY these ingredients: {items_list}

CUISINE: {cuisine}
PEOPLE: {people}
TIME: {cooking_time}
OCCASION: {preference}{f'''
PREFERRED DISH: {preferred_dish} (Include this dish or a close variation as the first recipe if feasible with the listed ingredients)''' if preferred_dish else ''}

RULES:
1. Create EXACTLY {dynamic_limit} recipes (different cooking methods: baked, pan-fried, steamed, grilled, etc.)
2. Use ONLY listed ingredients - NO oil, water, butter unless listed
3. NO "if available", "optional", or extra ingredients
4. Each recipe must be unique

Return a JSON array with {dynamic_limit} objects. Example for 3 recipes:
[
  {{"menu_name": "Pan-Seared Chicken with Potatoes", "description": "Chicken and potatoes cooked together with cumin and salt", "cooking_time": "30 min"}},
  {{"menu_name": "Baked Cumin Chicken", "description": "Oven-baked chicken seasoned with cumin and salt, served with potatoes", "cooking_time": "40 min"}},
  {{"menu_name": "Simple Chicken Potato Hash", "description": "Diced chicken and potatoes pan-cooked with cumin", "cooking_time": "25 min"}}
]

CRITICAL: Return ONLY the JSON array with {dynamic_limit} items. No text before or after.
"""

    try:
        print(f" Generating {dynamic_limit} recipes...")
        raw_content = call_llm(
            prompt,
            json_mode=False,
            temperature=0.8,
            max_tokens=4000,
            scenario="recipe_generation"
        )

        if not raw_content:
            print(" AI returned empty response")
            return {"status": "error", "message": "AI returned empty content."}, 500

        # ULTRA-ROBUST JSON CLEANING
        raw_content = raw_content.strip()
        
        # Remove markdown code blocks
        if raw_content.startswith('```'):
            lines = raw_content.split('\n')
            clean_lines = [line for line in lines if not line.strip().startswith('```')]
            raw_content = '\n'.join(clean_lines).strip()
        
        # Remove any text before first [ and after last ]
        first_bracket = raw_content.find('[')
        last_bracket = raw_content.rfind(']')
        
        if first_bracket != -1 and last_bracket != -1:
            raw_content = raw_content[first_bracket:last_bracket+1]
        
        print(f" AI Response (first 300 chars): {raw_content[:300]}")
        
        # Try to parse
        try:
            recipes_data = json.loads(raw_content)
        except json.JSONDecodeError as je:
            # FALLBACK 1: Remove URLs and markdown links
            print(f" JSON parse failed: {str(je)}")
            print(" Attempting to clean markdown links and URLs...")
            
            # Remove markdown links like [text](url)
            cleaned = re.sub(r'\[([^\]]+)\]\([^\)]+\)', r'\1', raw_content)
            
            # Try parsing again
            try:
                recipes_data = json.loads(cleaned)
                print(" Successfully parsed after removing markdown links")
            except json.JSONDecodeError:
                # FALLBACK 2: Try to extract just the array portion
                print(" Still failing, trying array extraction...")
                start_idx = cleaned.find('[')
                end_idx = cleaned.rfind(']')
                
                if start_idx != -1 and end_idx != -1:
                    array_content = cleaned[start_idx:end_idx+1]
                    try:
                        recipes_data = json.loads(array_content)
                        print(" Successfully extracted array")
                    except:
                        print(" CRITICAL: Could not parse JSON at all")
                        print(f"Raw content sample: {raw_content[:500]}")
                        return {"status": "error", "message": "AI returned unparseable format. Please try again."}, 500
                else:
                    return {"status": "error", "message": "AI returned invalid format. Please try again."}, 500

        # HANDLE DIFFERENT JSON STRUCTURES
        recipes = None
        
        # Case 1: Already a list
        if isinstance(recipes_data, list):
            recipes = recipes_data
            print(f" Format: Direct array with {len(recipes)} items")
        
        # Case 2: Dict with known keys
        elif isinstance(recipes_data, dict):
            # FIX: Check if this is a SINGLE RECIPE object (has menu_name, description, cooking_time)
            if 'menu_name' in recipes_data or 'description' in recipes_data or 'cooking_time' in recipes_data:
                # AI returned a single recipe dict instead of array - wrap it
                recipes = [recipes_data]
                print(f" Format: Single recipe dict - wrapped into array")
            else:
                # Try common keys
                for key in ["recipes", "Recipes", "data", "Data", "items", "Items", "menu"]:
                    if key in recipes_data:
                        recipes = recipes_data[key]
                        print(f" Format: Dict with key '{key}'")
                        break
                
                # If still not found, check if dict values contain a list
                if not recipes:
                    for key, value in recipes_data.items():
                        if isinstance(value, list) and len(value) > 0:
                            # Check if the list contains dict items (actual recipes)
                            if isinstance(value[0], dict) and 'menu_name' in value[0]:
                                recipes = value
                                print(f" Format: Dict with list in key '{key}'")
                                break
        
        # Validation
        if not isinstance(recipes, list) or len(recipes) == 0:
            print(" AI returned invalid format - no valid recipe list found")
            print(f"Full response structure: {type(recipes_data)}")
            print(f"Keys if dict: {list(recipes_data.keys()) if isinstance(recipes_data, dict) else 'N/A'}")
            return {"status": "error", "message": "AI did not generate valid recipes. Please try again."}, 500

        # CLEAN RECIPE ITEMS - Handle both dict and nested array formats
        cleaned_recipes = []
        for idx, item in enumerate(recipes):
            if isinstance(item, dict):
                # Normal dict format - ensure it has required fields
                if 'menu_name' in item or 'name' in item:
                    cleaned_item = {
                        "menu_name": item.get('menu_name') or item.get('name', f'Recipe {idx+1}'),
                        "description": item.get('description', 'A delicious dish'),
                        "cooking_time": item.get('cooking_time', '30 min')
                    }
                    cleaned_recipes.append(cleaned_item)
                else:
                    print(f" Skipping dict without name: {item}")
                    
            elif isinstance(item, list) and len(item) >= 2:
                # Nested array format: ["Name", {"description": ..., "cooking_time": ...}]
                name = str(item[0]) if item[0] else f'Recipe {idx+1}'
                details = item[1] if isinstance(item[1], dict) else {}
                cleaned_recipes.append({
                    "menu_name": name,
                    "description": details.get("description", "A delicious dish"),
                    "cooking_time": details.get("cooking_time", "30 min")
                })
            else:
                # Skip invalid items
                print(f" Skipping invalid recipe item at index {idx}: {type(item)}")
                continue

        recipes = cleaned_recipes
        
        if len(recipes) == 0:
            return {"status": "error", "message": "No valid recipes could be extracted. Please try again."}, 500

        print(f" Successfully cleaned {len(recipes)} recipes")

        # Generate only index 0 image immediately to avoid concurrent API rate-limit;
        # remaining dish images (index 1, 2, ...) are generated sequentially by frontend queue.
        if recipes:
            print(f" Generating initial image for index 0: {recipes[0].get('menu_name', 'food')}")
            recipes[0]['image_url'] = generate_image_with_gemini(recipes[0].get('menu_name', 'food'))
            for recipe in recipes[1:]:
                recipe['image_url'] = ""

        # Save to database
        generated_id = None
        if conn:
            try:
                save_cursor = conn.cursor()
                all_recipes_json = json.dumps(recipes)

                new_table_sql = """
                    INSERT INTO generated_recipes 
                    (user_id, ingredients, cuisine_preference, number_of_people, cooking_time, cooking_preference, recipe_list) 
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                """
                save_cursor.execute(new_table_sql, (
                    user_id, ingredients_json, cuisine, people, cooking_time, preference, all_recipes_json
                ))
                generated_id = save_cursor.lastrowid
                conn.commit()
                save_cursor.fetchall()
                save_cursor.close()
                print(" Saved to database")
            except Exception as e_db:
                print(f" DB save failed: {str(e_db)}")
            finally:
                if conn:
                    conn.close()

        batch_ctx = _build_context_label(ingredients_json, cuisine)
        for recipe in recipes:
            recipe['batch_context'] = batch_ctx
            recipe['cuisine'] = cuisine or ""
            if generated_id:
                recipe['generated_id'] = generated_id

        print(f" Generated {len(recipes)} recipes successfully")
        return {
            "status": "success",
            "user_id": user_id,
            "data": {
                "recipes": recipes,
                "total_recipes": len(recipes)
            }
        }, 200

    except json.JSONDecodeError as je:
        if conn: conn.close()
        print(f" JSON decode error: {str(je)}")
        print(f"Raw content: {raw_content[:500]}")
        return {"status": "error", "message": "AI returned invalid JSON format. Please try again."}, 500
    
    except Exception as e:
        if conn: conn.close()
        print(f" Error: {str(e)}")
        return {"status": "error", "message": f"Recipe generation failed: {str(e)}"}, 500


def _build_context_label(raw_ing, cuisine):
    parts = []
    if raw_ing:
        try:
            ing_list = json.loads(raw_ing) if isinstance(raw_ing, str) else raw_ing
            if isinstance(ing_list, list) and ing_list:
                parts.append(", ".join(i.get('name', str(i)) if isinstance(i, dict) else str(i) for i in ing_list))
        except Exception:
            pass
    if cuisine:
        parts.append(str(cuisine))
    return " + ".join(p for p in parts if p)


def get_latest_generated_recipes_controller(user_id):
    """Fetch ALL generated_recipes rows for user joined with saved_recipes, saved_meals, and community images via SP."""
    conn = get_db_connection()
    if not conn:
        return {"status": "error", "message": "Database connection failed."}, 500

    try:
        cursor = conn.cursor(dictionary=True)
        cursor.callproc('sp_get_latest_generated_recipes', (user_id,))
        result_sets = [res.fetchall() for res in cursor.stored_results()]
        cursor.close()

        all_rows = result_sets[0] if len(result_sets) > 0 else []
        saved_rows = result_sets[1] if len(result_sets) > 1 else []
        meal_rows = result_sets[2] if len(result_sets) > 2 else []
        community_rows = result_sets[3] if len(result_sets) > 3 else []

        if not all_rows:
            return {
                "status": "success",
                "data": {"recipes": [], "context": ""}
            }, 200

        saved_names = {(r.get('menu_name') or '').strip().lower() for r in saved_rows}
        meal_names = {(r.get('menu_name') or '').strip().lower() for r in meal_rows}
        community_images = {}
        for row in community_rows:
            key = (row.get('menu_name') or '').strip().lower()
            if key and key not in community_images and row.get('image_url'):
                community_images[key] = row['image_url']

        merged_recipes = []
        seen_names = set()
        for row in all_rows:
            row_id = row.get('id')
            row_cuisine = row.get('cuisine_preference') or ''
            row_context = _build_context_label(row.get('ingredients'), row_cuisine)
            raw_list = row.get('recipe_list')
            row_recipes = json.loads(raw_list) if isinstance(raw_list, str) else (raw_list or [])
            for rec in row_recipes:
                if not isinstance(rec, dict):
                    continue
                key = (rec.get('menu_name') or '').strip().lower()
                if not key or key in seen_names:
                    continue
                seen_names.add(key)
                rec['generated_id'] = row_id
                rec['batch_context'] = row_context
                rec['cuisine'] = row_cuisine
                rec['is_saved'] = key in saved_names
                rec['is_in_meal_plan'] = key in meal_names
                if key in community_images:
                    rec['image_url'] = community_images[key]
                merged_recipes.append(rec)

        latest_context = _build_context_label(all_rows[0].get('ingredients'), all_rows[0].get('cuisine_preference'))

        return {
            "status": "success",
            "data": {
                "recipes": merged_recipes,
                "context": latest_context
            }
        }, 200
    except Exception as e:
        return {"status": "error", "message": f"Failed to load generated recipes: {str(e)}"}, 500
    finally:
        if conn and conn.is_connected():
            conn.close()


def generate_dish_image_controller(user_id, data):
    """Generate and cache a single dish image sequentially and persist into generated_recipes via SP."""
    menu_name = (data.get('menu_name') or '').strip()
    generated_id = data.get('generated_id')
    if not menu_name:
        return {"status": "error", "message": "menu_name is required."}, 400

    image_url = generate_image_with_gemini(menu_name)
    if image_url and generated_id and user_id:
        conn = get_db_connection()
        if conn:
            try:
                cursor = conn.cursor(dictionary=True)
                cursor.execute(
                    "SELECT recipe_list FROM generated_recipes WHERE id = %s AND user_id = %s LIMIT 1",
                    (generated_id, user_id),
                )
                row = cursor.fetchone()
                if row and row.get('recipe_list'):
                    rlist = json.loads(row['recipe_list']) if isinstance(row['recipe_list'], str) else row['recipe_list']
                    target = menu_name.lower()
                    updated = False
                    for item in rlist or []:
                        if isinstance(item, dict) and (item.get('menu_name') or '').strip().lower() == target:
                            item['image_url'] = image_url
                            updated = True
                            break
                    if updated:
                        cursor.callproc(
                            'sp_update_generated_recipe_image',
                            (user_id, int(generated_id), json.dumps(rlist)),
                        )
                        conn.commit()
                cursor.close()
            except Exception as db_err:
                print(f"Sequential image DB update warning: {db_err}")
            finally:
                if conn and conn.is_connected():
                    conn.close()

    return {
        "status": "success",
        "menu_name": menu_name,
        "image_url": image_url or ""
    }, 200


def delete_generated_recipe_controller(user_id, data):
    """Delete a single dish or whole batch from generated_recipes via SP (never touches saved_recipes/saved_meals)."""
    generated_id = data.get('generated_id')
    menu_name = (data.get('menu_name') or '').strip()

    if not generated_id:
        return {"status": "error", "message": "generated_id is required."}, 400

    conn = get_db_connection()
    if not conn:
        return {"status": "error", "message": "Database connection failed."}, 500

    try:
        cursor = conn.cursor(dictionary=True)
        if not menu_name:
            cursor.callproc('sp_delete_generated_recipe', (user_id, int(generated_id), None, 1))
            conn.commit()
            cursor.close()
            return {"status": "success", "message": "Generated batch deleted successfully."}, 200

        cursor.execute(
            "SELECT recipe_list FROM generated_recipes WHERE id = %s AND user_id = %s LIMIT 1",
            (int(generated_id), user_id),
        )
        row = cursor.fetchone()
        if not row:
            cursor.close()
            return {"status": "error", "message": "Generated recipe batch not found."}, 404

        rlist = json.loads(row['recipe_list']) if isinstance(row['recipe_list'], str) else (row['recipe_list'] or [])
        target = menu_name.lower()
        remaining = [
            item for item in rlist
            if not (isinstance(item, dict) and (item.get('menu_name') or '').strip().lower() == target)
        ]

        delete_row = 1 if len(remaining) == 0 else 0
        updated_json = None if delete_row == 1 else json.dumps(remaining)
        cursor.callproc('sp_delete_generated_recipe', (user_id, int(generated_id), updated_json, delete_row))
        conn.commit()
        cursor.close()
        return {"status": "success", "message": "Generated dish removed successfully."}, 200
    except Exception as e:
        return {"status": "error", "message": f"Failed to delete generated dish: {str(e)}"}, 500
    finally:
        if conn and conn.is_connected():
            conn.close()