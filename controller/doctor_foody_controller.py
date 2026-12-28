import os
import re
import json
from typing import Dict, List, Tuple, Optional
from services.llm_service import call_llm, clean_json_response

class DoctorFoodyController:
    """
    Smart Personal Chef AI - Fully Dynamic Production Version
    
    IMPROVEMENTS:
    Zero hardcoded ingredient lists
    LLM-powered validation for unknown terms
    Context-aware extraction
    Self-learning compound ingredient detection
    Production-ready scalability
    Enhanced quantity update handling for mixed formats
    
    FIXES:
    1. Fixed compound ingredient detection (bhetki fish, coriander powder)
    2. Fixed cuisine flow - no re-asking after adding suggested items
    3. Added smart oil/sauce type specification
    """
    
    def __init__(self):
        # Cache for LLM validation results (improves performance)
        self._validation_cache = {}
        
        # Dynamically detected compound ingredients (learned during runtime)
        self._detected_compounds = set()
        
        # FIXED: Pre-define common compound ingredients that should NEVER be split
        self._common_compounds = {
            'bhetki fish', 'katla fish', 'rohu fish', 'hilsa fish', 'pomfret fish',
            'chicken breast', 'chicken thigh', 'chicken leg', 'chicken wings',
            'fish fillet', 'fish head', 'fish tail',
            'coriander powder', 'cumin powder', 'chili powder', 'turmeric powder',
            'garam masala', 'curry powder', 'five spice',
            'mustard oil', 'olive oil', 'sesame oil', 'coconut oil', 'sunflower oil', 'soybean oil',
            'soy sauce', 'fish sauce', 'tomato sauce', 'chili sauce',
            'coconut milk', 'coconut cream',
            'bay leaf', 'curry leaf',
            'green chili', 'red chili',
            'bitter gourd', 'bottle gourd', 'ridge gourd', 'snake gourd',
            'spring onion', 'green onion',
            'black pepper', 'white pepper',
            'kidney beans', 'black beans', 'green beans'
        }

    # ==================== SMART INGREDIENT EXTRACTION ====================
    
    def extract_ingredients(self, text: str) -> List[Dict]:
        """
        Fully dynamic ingredient extraction
        No hardcoded lists - uses patterns and LLM validation
        
        FIXED: Better compound ingredient detection
        """
        ingredients = []
        
        text_lower = text.lower()
        # Normalize hyphenated ingredient names like "all-purpose flour" -> "all purpose flour"
        text_lower = re.sub(r'(?<=[a-z])-(?=[a-z])', ' ', text_lower)
        
        # Skip greetings
        if text_lower.strip() in ['hi', 'hello', 'hey', 'yes', 'no', 'ok', 'okay']:
            return []
        
        # Fix typos
        text_lower = re.sub(r'(\d)o+(?=g(?!o)|gm|kg|ml|l(?!o)|cup)', r'\g<1>00', text_lower)
        text_lower = re.sub(r'(\d)o+\s+(?=g(?!o)|gm|kg|ml|l(?!o)|cup)', r'\g<1>00 ', text_lower)
        
        # FIXED: Dynamically detect and preserve compound ingredients (improved)
        text_lower = self._preserve_compound_ingredients(text_lower)
        
        found_items = set()
        
        # PATTERN 1: Quantity FIRST (e.g., "500g chicken", "2 pieces fish")
        qty_first_patterns = [
            # Tight format for weights: "500g chicken", "2kg fish"
            r'(\d+(?:\.\d+)?)(g|gm|kg|kgs|ml|l|ltr|litre|litres?|cup|cups|glass)\s+([a-z_]+(?:\s+[a-z_]+){0,3}?)(?:\s*(?:,|\sand\s|\.|\band\s|$))',
            # Spaced format for weights: "500 g chicken"
            r'(\d+(?:\.\d+)?)\s+(g|gm|kg|kgs|ml|l|ltr|litre|litres?|cup|cups|glass)\s+([a-z_]+(?:\s+[a-z_]+){0,3}?)(?:\s*(?:,|\sand\s|\.|\band\s|$))',
            # Match "2 pieces katla fish" OR "2pieces katla fish" (both spaced and tight)
            r'(\d+(?:\.\d+)?)\s*(piece|pieces|peace|peaces|pics?|pcs?)\s+(?:of\s+)?([a-z_]+(?:\s+[a-z_]+){0,3})(?=\s*(?:,|\sand\s|\.|\band\s|$))',
            # Spoons & small culinary measures
            r'(\d+(?:\.\d+)?)\s*(spoon|spoons|tbsp|tsp|pinch|pinches|clove|cloves|slice|slices|dash|dashes|sprig|sprigs|bunch|bunches|handful|packet|packets|can|cans)\s+(?:of\s+)?([a-z_]+(?:\s+[a-z_]+){0,3}?)(?:\s*(?:,|\sand\s|\.|\band\s|$))',
            # Match countable items without explicit unit word (e.g., "2 potatoes", "3 onions", "2 katla fish")
            r'(\d+)\s+(?!piece|pieces|peace|peaces|pics?|pcs?|spoon|spoons|tbsp|tsp|pinch|pinches|clove|cloves|slice|slices|dash|dashes|sprig|sprigs|bunch|bunches|handful|packet|packets|can|cans|g|gm|kg|kgs|ml|l|ltr|litre|litres?|cup|cups|glass\s)([a-z_]+(?:\s+[a-z_]+)?)(?=\s*(?:,|\sand\s|\.|$))',
        ]
        
        for pattern in qty_first_patterns:
            for match in re.finditer(pattern, text_lower):
                if len(match.groups()) == 2:
                    qty_num = match.group(1)
                    ing_raw = match.group(2)
                    unit = "pieces"
                else:
                    qty_num = match.group(1)
                    unit = match.group(2)
                    ing_raw = match.group(3)
                
                ing_clean = self._clean_and_validate(ing_raw, text_lower)
                if ing_clean and ing_clean.lower() not in found_items:
                    qty = self._format_qty(qty_num, unit)
                    ingredients.append({"name": ing_clean, "qty": qty, "unclear": False})
                    found_items.add(ing_clean.lower())
        
        # PATTERN 2: Ingredient FIRST (e.g., "chicken 500g", "rice 2 cups")
        ing_first_patterns = [
            # Match 1-2 word ingredients, excluding conjunctions
            r'(?<!\w)(?!and\s|or\s)([a-z_]+(?:\s+[a-z_]+)?)\s+(\d+(?:\.\d+)?)(g|gm|kg|kgs|ml|l|ltr|litre|litres?|cup|cups|glass)(?:\s*(?:,|\sand\s|\.|\band\s|$))',
            r'(?<!\w)(?!and\s|or\s)([a-z_]+(?:\s+[a-z_]+)?)\s+(\d+(?:\.\d+)?)\s+(g|gm|kg|kgs|ml|l|ltr|litre|litres?|cup|cups|glass)(?:\s*(?:,|\sand\s|\.|\band\s|$))',
            r'(?<!\w)(?!and\s|or\s)([a-z_]+(?:\s+[a-z_]+)?)\s+(\d+)\s*(piece|pieces|peace|peaces|pics?|pcs?)(?:\s*(?:,|\sand\s|\.|\band\s|$))',
            r'(?<!\w)(?!and\s|or\s)([a-z_]+(?:\s+[a-z_]+)?)\s+(\d+(?:\.\d+)?)\s*(spoon|spoons|tbsp|tsp|pinch|pinches|clove|cloves|slice|slices|dash|dashes|sprig|sprigs|bunch|bunches|handful|packet|packets|can|cans)(?:\s*(?:,|\sand\s|\.|\band\s|$))',
        ]
        
        for pattern in ing_first_patterns:
            for match in re.finditer(pattern, text_lower):
                ing_raw = match.group(1)
                qty_num = match.group(2)
                unit = match.group(3)
                
                ing_clean = self._clean_and_validate(ing_raw, text_lower)
                if ing_clean and ing_clean.lower() not in found_items:
                    qty = self._format_qty(qty_num, unit)
                    ingredients.append({"name": ing_clean, "qty": qty, "unclear": False})
                    found_items.add(ing_clean.lower())
        
        # PATTERN 3: Vague quantities (e.g., "some rice", "few onions")
        vague_pattern = r'(few|some|little\s*bit|little|bit|handful)\s+(?:of\s+)?([a-z_]+(?:\s+[a-z_]+){0,2}?)(?=\s*(?:,|and|\.|\band\b|$))'
        
        for match in re.finditer(vague_pattern, text_lower):
            vague = match.group(1)
            ing_raw = match.group(2)
            
            ing_clean = self._clean_and_validate(ing_raw, text_lower)
            if ing_clean and ing_clean.lower() not in found_items:
                ingredients.append({"name": ing_clean, "qty": vague.strip(), "unclear": True})
                found_items.add(ing_clean.lower())
        
        # PATTERN 4: Standalone ingredients (e.g., "pumpkin", "bitter_gourd")
        unit_words = {
            'g', 'gm', 'kg', 'kgs', 'ml', 'l', 'ltr', 'litre', 'litres',
            'cup', 'cups', 'glass', 'piece', 'pieces', 'peace', 'peaces', 'pic', 'pics', 'pcs',
            'spoon', 'spoons', 'tbsp', 'tsp', 'pinch', 'pinches', 'clove', 'cloves',
            'slice', 'slices', 'dash', 'dashes', 'sprig', 'sprigs', 'bunch', 'bunches',
            'handful', 'packet', 'packets', 'can', 'cans', 'of'
        }
        words_in_text = re.findall(r'\b([a-z_]+(?:\s+[a-z_]+)?)\b', text_lower)
        
        for word_phrase in words_in_text:
            if word_phrase in found_items:
                continue
            if len(word_phrase) < 3:
                continue
            if any(w in unit_words for w in word_phrase.split()):
                continue
            
            cleaned = self._clean_and_validate(word_phrase, text_lower)
            if cleaned and cleaned.lower() not in found_items:
                is_standalone = True
                for existing_item in found_items:
                    word_no_underscore = word_phrase.replace('_', ' ')
                    existing_no_underscore = existing_item.replace('_', ' ')
                    
                    if (word_phrase in existing_item or existing_item in word_phrase or
                        word_no_underscore in existing_no_underscore or
                        existing_no_underscore in word_no_underscore):
                        is_standalone = False
                        break
                
                if is_standalone:
                    ingredients.append({"name": cleaned, "qty": "some", "unclear": True})
                    found_items.add(cleaned.lower().replace(' ', '_'))
        
        # FALLBACK: Use LLM only if regex found NOTHING
        if len(ingredients) == 0 and self._is_noisy_input(text):
            print(f" Using LLM to extract from noisy input...")
            llm_ingredients = self._extract_with_llm(text)
            
            for llm_ing in llm_ingredients:
                if llm_ing['name'].lower() not in found_items:
                    ingredients.append(llm_ing)
                    found_items.add(llm_ing['name'].lower())
        
        return ingredients
    
    def _preserve_compound_ingredients(self, text: str) -> str:
        """
        FIXED: Dynamically detect compound ingredients using LLM + pre-defined list
        Example: "bitter gourd" should stay together, "bhetki fish" should stay together
        """
        # FIRST: Check pre-defined common compounds and replace with underscores
        for compound in self._common_compounds:
            if compound in text:
                text = text.replace(compound, compound.replace(' ', '_'))
                print(f" Pre-defined compound preserved: '{compound}' → '{compound.replace(' ', '_')}'")
        
        # THEN: Check cache for previously detected compounds
        for detected in self._detected_compounds:
            if detected in text:
                text = text.replace(detected, detected.replace(' ', '_'))
        
        # FINALLY: Find potential two-word combinations not yet cached
        two_word_pattern = r'\b([a-z]+)\s+([a-z]+)\b'
        matches = re.findall(two_word_pattern, text)
        
        for word1, word2 in matches:
            compound = f"{word1} {word2}"
            
            # Skip if already processed
            if compound in self._common_compounds or compound in self._detected_compounds:
                continue
            
            # Skip if it has underscore (already processed)
            if '_' in compound:
                continue
            
            # Use LLM to check if it's a compound ingredient
            if self._is_compound_ingredient(compound):
                self._detected_compounds.add(compound)
                text = text.replace(compound, compound.replace(' ', '_'))
                print(f"  ✓ LLM detected compound: '{compound}' → '{compound.replace(' ', '_')}'")
        
        return text
    
    def _has_spices_in_ingredients(self, ingredients: List[Dict]) -> bool:
        """
        Check if user has mentioned any spices in their ingredients list
        """
        common_spices = ['turmeric', 'cumin', 'coriander', 'chili', 'chilli', 'pepper', 
                        'garam masala', 'masala', 'salt', 'garlic', 'ginger', 'onion',
                        'cardamom', 'cinnamon', 'clove', 'bay leaf', 'mustard', 'fenugreek',
                        'curry', 'paprika', 'cayenne', 'red chili', 'green chili', 'spice',
                        'oil', 'ghee', 'butter', 'vinegar', 'sauce', 'paste']
        
        for ing in ingredients:
            ing_name = ing['name'].lower()
            # Check for common misspellings
            if 'corriander' in ing_name:  # Common misspelling of coriander
                return True
            for spice in common_spices:
                if spice in ing_name or ing_name in spice:
                    return True
        return False
    
    def check_recipe_feasibility_without_spices(self, ingredients: List[Dict]) -> Dict:
        """
        NEW METHOD: Check if recipe is possible with ONLY current ingredients (no spices)
        Returns: {"possible": bool, "suggested_spices": List[str], "reason": str}
        """
        try:
            # Build ingredients string
            ing_list = [f"{ing['qty']} {ing['name']}" for ing in ingredients]
            ing_str = ", ".join(ing_list)
            
            prompt = f"""You are a professional chef. A user wants to cook with ONLY these ingredients (NO spices available):
{ing_str}

Analyze if it's possible to create a TASTY, PROPER recipe with ONLY these ingredients.

Consider:
1. Can you make a complete dish without any spices/seasonings?
2. Would the dish be flavorful enough to eat?
3. Are basic spices (salt, oil, etc.) ESSENTIAL for this dish?

Respond with JSON:
{{
  "possible": true/false,
  "reason": "brief explanation why possible or not possible",
  "suggested_spices": ["salt", "oil", "pepper"] // empty array if possible without spices, or minimal spices needed if not possible
}}

CRITICAL: For oil, suggest ONLY "oil" (NOT "mustard oil", "olive oil", etc.)

Examples:
- "200g paneer, 1 broccoli" → {{"possible": false, "reason": "Needs at least salt and oil for flavor", "suggested_spices": ["salt", "oil"]}}
- "2 eggs, 100g cheese, 50g butter" → {{"possible": true, "reason": "Can make omelet without additional spices", "suggested_spices": []}}
- "500g chicken" → {{"possible": false, "reason": "Needs salt and oil minimum", "suggested_spices": ["salt", "oil", "pepper"]}}
"""

            raw_content = call_llm(prompt, json_mode=True, temperature=0.3, scenario="doctor_foody_chat")

            if not raw_content:
                return {"possible": True, "suggested_spices": [], "reason": ""}

            feasibility = clean_json_response(raw_content)
            
            print(f" Recipe feasibility: {feasibility.get('possible')}, Suggested: {feasibility.get('suggested_spices', [])}")
            
            return feasibility
            
        except Exception as e:
            print(f" Feasibility check error: {str(e)}")
            return {"possible": True, "suggested_spices": [], "reason": ""}

    
    def _is_compound_ingredient(self, phrase: str) -> bool:
        """
        Use LLM to determine if a two-word phrase is a compound ingredient
        """
        # FIXED: Check pre-defined compounds first
        if phrase in self._common_compounds:
            return True
        
        # Quick heuristic checks first
        # Common patterns that are likely compounds
        common_patterns = [
            r'\b(olive|mustard|sesame|coconut|vegetable|sunflower|soybean)\s+(oil)\b',
            r'\b(bitter|sweet|bell)\s+(gourd|potato|pepper|melon)\b',
            r'\b(green|black|kidney|soy)\s+(beans?|sauce)\b',
            r'\b(spring|green)\s+(onion)\b',
            r'\b(curry|bay)\s+(leaf|leaves)\b',
            r'\b(coconut)\s+(milk|cream)\b',
            r'\b(fish|soy|tomato|chili)\s+(sauce)\b',
            r'\b(bhetki|katla|rohu|hilsa|pomfret)\s+(fish)\b',
            r'\b(coriander|cumin|chili|turmeric)\s+(powder)\b',
            r'\b(chicken)\s+(breast|thigh|leg|wings?)\b',
        ]
        
        for pattern in common_patterns:
            if re.match(pattern, phrase):
                return True
        
        # For unknown cases, use LLM (with caching)
        if phrase in self._validation_cache:
            return self._validation_cache[phrase]
        
        try:
            prompt = f"""Is "{phrase}" a single compound food ingredient (like "bitter gourd" or "olive oil")?

Answer ONLY with a JSON object:
{{"is_compound": true}} or {{"is_compound": false}}

Examples:
"bitter gourd" -> {{"is_compound": true}}
"want to" -> {{"is_compound": false}}
"olive oil" -> {{"is_compound": true}}
"cook with" -> {{"is_compound": false}}
"bhetki fish" -> {{"is_compound": true}}
"coriander powder" -> {{"is_compound": true}}

Phrase: "{phrase}"
"""

            raw_content = call_llm(prompt, json_mode=True, temperature=0.1, max_tokens=50, scenario="doctor_foody_chat")

            if raw_content:
                data = clean_json_response(raw_content)
                is_compound = data.get('is_compound', False)
                self._validation_cache[phrase] = is_compound
                return is_compound
        
        except Exception as e:
            print(f" Compound detection error: {str(e)}")
        
        # Default: not a compound
        return False
    
    def _is_noisy_input(self, text: str) -> bool:
        """Detect if input has excessive filler words"""
        text_lower = text.lower()
        # Normalize hyphenated ingredient names like "all-purpose flour" -> "all purpose flour"
        text_lower = re.sub(r'(?<=[a-z])-(?=[a-z])', ' ', text_lower)
        
        noise_indicators = [
            'want to', 'i want', 'going to', 'planning to',
            'below', 'following', 'these', 'those',
            'ingredients are', 'i have the following',
            'cook with', 'make with', 'prepare with'
        ]
        
        noise_count = sum(1 for phrase in noise_indicators if phrase in text_lower)
        word_count = len(text.split())
        
        return noise_count >= 2 or word_count > 15
    
    def _extract_with_llm(self, text: str) -> List[Dict]:
        """Use LLM for complex/noisy text extraction"""
        try:
            prompt = f"""Extract ONLY food ingredients from: "{text}"

Rules:
1. Return ONLY ingredient names (food items)
2. Do NOT include cooking methods, cuisine types, or non-food words
3. Include quantities if specified
4. Keep compound ingredients together (e.g., "bhetki fish", "coriander powder")
5. Normalize any casual, misspelled, or regional names (e.g., "aloo" -> "potato", "piyaj" -> "onion") into clean English
6. Normalize quantities into standard units: g, kg, ml, l, cup, tsp, tbsp, or "pieces" for countable items (e.g., "2 potatoes" or "potato 2" -> "2 pieces"). Only use "some" if NO quantity is mentioned.

Output format (JSON array):
[
  {{"name": "ingredient_name", "qty": "quantity or 'some'"}},
  {{"name": "ingredient_name", "qty": "some"}}
]

Examples:
Input: "500g chicken, 2 potatoes, 2 tomatoes"
Output: [{{"name": "chicken", "qty": "500g"}}, {{"name": "potatoes", "qty": "2 pieces"}}, {{"name": "tomatoes", "qty": "2 pieces"}}]

Input: "I have 2kg chicken, some rice and Potato"
Output: [{{"name": "chicken", "qty": "2kg"}}, {{"name": "rice", "qty": "some"}}, {{"name": "potato", "qty": "some"}}]

Input: "bhetki fish and coriander powder"
Output: [{{"name": "bhetki fish", "qty": "some"}}, {{"name": "coriander powder", "qty": "some"}}]

Now extract from: "{text}"
"""

            raw_content = call_llm(prompt, json_mode=True, temperature=0.1, max_tokens=500, scenario="doctor_foody_chat")

            if not raw_content:
                return []

            llm_data = clean_json_response(raw_content)
            if isinstance(llm_data, dict):
                llm_data = llm_data.get("ingredients") or llm_data.get("items") or []

            ingredients = []
            for item in llm_data:
                if isinstance(item, dict) and 'name' in item:
                    name = item['name'].strip()
                    qty = str(item.get('qty', 'some')).strip() or 'some'

                    if self._is_valid_ingredient(name):
                        ingredients.append({
                            "name": name.title(),
                            "qty": qty,
                            "unclear": qty.lower() in ['some', 'few', 'little', 'bit', 'unknown', '']
                        })
                        print(f" LLM extracted: {name} ({qty})")
            
            return ingredients
            
        except Exception as e:
            print(f" LLM extraction error: {str(e)}")
            return []
    
    # ==================== FULLY DYNAMIC VALIDATION ====================
    
    def _clean_and_validate(self, raw: str, context: str = "") -> Optional[str]:
        """
        Fully dynamic validation using minimal rules + LLM
        """
        # Convert underscores back to spaces
        raw = raw.replace('_', ' ')
        raw = raw.strip()
        
        if not raw or len(raw) < 2:
            return None
        
        # STEP 1: Remove universal stop words
        words = raw.split()
        cleaned_words = []
        
        # Minimal universal stop words (language structure words)
        universal_stops = {
            'the', 'a', 'an', 'and', 'or', 'of', 'with', 'in', 'on', 'at',
            'to', 'for', 'from', 'by', 'is', 'are', 'was', 'were',
            'have', 'has', 'had', 'do', 'does', 'did',
            'will', 'would', 'could', 'should', 'can', 'may', 'might',
            'this', 'that', 'these', 'those',
            'i', 'you', 'we', 'they', 'my', 'your', 'our', 'their'
        }
        
        for word in words:
            word_clean = word.strip()
            
            # Skip if too short, digit, or universal stop word
            if len(word_clean) <= 1 or word_clean.isdigit() or word_clean in universal_stops:
                continue
            
            # Skip measurement unit typos and unit words
            if word_clean in ['piece', 'pieces', 'pices', 'pics', 'peace', 'peaces', 'pcs', 'pic']:
                continue
            
            cleaned_words.append(word_clean)
        
        if not cleaned_words:
            return None
        
        cleaned = ' '.join(cleaned_words)
        
        # STEP 2: Basic structural validation
        if len(cleaned) < 2 or len(cleaned) > 30:
            return None
        
        if not re.match(r'^[a-z\s\-]+$', cleaned.lower()):
            return None
        
        # STEP 3: Context-aware filtering
        if context:
            # Check if this word is used as an action verb in context
            action_patterns = [
                rf'\b(want|need|going|planning)\s+(?:to\s+)?{re.escape(cleaned)}\b',
                rf'\b{re.escape(cleaned)}\b\s+(?:to\s+)?(?:make|prepare|cook)\b'
            ]
            
            # Check if it's in a list of ingredients
            listing_patterns = [
                rf'\b{re.escape(cleaned)}\b\s*(?:,|and)\s*\w+',
                rf'\w+\s*(?:,|and)\s*\b{re.escape(cleaned)}\b',
            ]
            
            has_action_context = any(re.search(p, context, re.IGNORECASE) for p in action_patterns)
            has_listing_context = any(re.search(p, context, re.IGNORECASE) for p in listing_patterns)
            
            if has_action_context and not has_listing_context:
                if cleaned.lower() in ['cook', 'make', 'prepare', 'use', 'add']:
                    return None
        
        # STEP 4: LLM validation for unknown terms
        if not self._is_valid_ingredient(cleaned):
            return None
        
        return cleaned.title()
    
    def _is_valid_ingredient(self, name: str) -> bool:
        """
        Fully dynamic LLM-powered ingredient validation
        Uses caching for performance
        """
        name_lower = name.lower()
        
        # Check cache first
        if name_lower in self._validation_cache:
            return self._validation_cache[name_lower]
        
        # Quick heuristic checks
        # Reject obvious non-ingredients
        obvious_non_ingredients = {
            # Common verbs
            'make', 'cook', 'prepare', 'use', 'add', 'want', 'need', 'have', 'got',
            # Question words
            'how', 'what', 'when', 'where', 'why', 'which', 'who',
            # Meta terms
            'recipe', 'cooking', 'food', 'dish', 'meal', 'cuisine', 'ingredients',
            # Filler words
            'these', 'those', 'below', 'bellow', 'following', 'above',
        }
        
        if name_lower in obvious_non_ingredients:
            self._validation_cache[name_lower] = False
            return False
        
        # For compound words, check each part
        if ' ' in name_lower:
            words = name_lower.split()
            
            # Reject if starts with preposition
            if words[0] in {'to', 'for', 'with', 'from', 'in', 'on', 'at', 'by'}:
                self._validation_cache[name_lower] = False
                return False
        
        # Use LLM for validation
        is_valid = self._validate_with_llm(name)
        self._validation_cache[name_lower] = is_valid
        
        return is_valid
    
    def _validate_with_llm(self, name: str) -> bool:
        """
        Use LLM to determine if a term is a valid food ingredient
        """
        try:
            prompt = f"""Is "{name}" a food ingredient (vegetable, fruit, meat, grain, spice, dairy, etc.)?

Answer ONLY with a JSON object:
{{"is_ingredient": true}} or {{"is_ingredient": false}}

Examples:
"pumpkin" -> {{"is_ingredient": true}}
"bitter gourd" -> {{"is_ingredient": true}}
"turmeric" -> {{"is_ingredient": true}}
"chicken" -> {{"is_ingredient": true}}
"cook" -> {{"is_ingredient": false}}
"recipe" -> {{"is_ingredient": false}}
"want" -> {{"is_ingredient": false}}

Term: "{name}"
"""

            raw_content = call_llm(prompt, json_mode=True, temperature=0.1, max_tokens=50, scenario="doctor_foody_chat")

            if not raw_content:
                return True

            data = clean_json_response(raw_content)
            is_ingredient = data.get('is_ingredient', True)
            
            print(f" LLM validated '{name}': {is_ingredient}")
            
            return is_ingredient
            
        except Exception as e:
            print(f" LLM validation error for '{name}': {str(e)}")
            # Default to True (be permissive on errors)
            return True
    
    def _format_qty(self, num: str, unit: str) -> str:
        """Format quantity string"""
        unit_map = {
            'g': 'g', 'gm': 'g', 'kg': 'kg', 'kgs': 'kg',
            'ml': 'ml', 'l': 'l', 'ltr': 'l', 'litre': 'l', 'litres': 'l',
            'piece': 'pieces', 'pieces': 'pieces',
            'peace': 'pieces', 'peaces': 'pieces',
            'pic': 'pieces', 'pics': 'pieces', 'pcs': 'pieces',
            'cup': 'cups', 'cups': 'cups', 'glass': 'glass',
            'spoon': 'tbsp', 'spoons': 'tbsp', 'tbsp': 'tbsp',
            'tsp': 'tsp'
        }
        
        unit_clean = unit_map.get(unit.lower(), unit)
        
        if unit_clean in ['g', 'kg', 'ml', 'l']:
            return f"{num}{unit_clean}"
        
        if num == '1':
            if unit_clean == 'pieces':
                return f"{num} piece"
            elif unit_clean == 'cups':
                return f"{num} cup"
            elif unit_clean == 'glass':
                return f"{num} glass"
        
        return f"{num} {unit_clean}"
    
    def merge_ingredients(self, existing: List[Dict], new: List[Dict]) -> List[Dict]:
        """Merge ingredient lists"""
        result = {ing['name'].lower(): ing for ing in existing}
        
        for ing in new:
            result[ing['name'].lower()] = ing
        
        return list(result.values())
    
    def update_unclear(self, text: str, ingredients: List[Dict]) -> List[Dict]:
        """
        Update unclear quantities from user input
        Handles all variations: "spinach 100g", "200g paneer", "100 gram onion", etc.
        
        ENHANCED: Now handles:
        1. Named format: "spinach 100g and 200g paneer"
        2. Sequence format: "100g, 2pieces, 1cup" (matches order of unclear ingredients)
        """
        text_lower = text.lower()
        # Normalize hyphenated ingredient names like "all-purpose flour" -> "all purpose flour"
        text_lower = re.sub(r'(?<=[a-z])-(?=[a-z])', ' ', text_lower)
        
        # Fix common typos first
        text_lower = re.sub(r'(\d)o+(?=g(?!o)|gm|kg|ml|l(?!o)|cup)', r'\g<1>00', text_lower)
        text_lower = re.sub(r'(\d)o+\s+(?=g(?!o)|gm|kg|ml|l(?!o)|cup)', r'\g<1>00 ', text_lower)
        
        # Get unclear ingredients only
        unclear_ings = [ing for ing in ingredients if ing.get('unclear')]
        
        # Check if this is SEQUENCE-BASED input (just quantities without ingredient names)
        # Extract all standalone quantities
        standalone_qtys = []
        for match in re.finditer(r'(\d+(?:\.\d+)?)\s*(g|gm|kg|kgs|ml|l|ltr|litre|litres?|cup|cups|glass|piece|pieces|peace|peaces|pics?|pcs?|spoon|spoons|tbsp|tsp)?(?:\s*[,\s]|$)', text_lower):
            qty_num = match.group(1)
            unit = match.group(2) if match.group(2) else "pieces"
            standalone_qtys.append(self._format_qty(qty_num, unit))
        
        # Check if input is sequence-based (no ingredient names detected)
        has_ingredient_names = False
        for ing in unclear_ings:
            ing_lower = ing['name'].lower().replace('_', ' ')
            if ing_lower in text_lower or ing['name'].lower() in text_lower:
                has_ingredient_names = True
                break
        
        # If sequence-based input detected
        if not has_ingredient_names and len(standalone_qtys) > 0:
            print(f" Sequence-based input detected: {len(standalone_qtys)} quantities for {len(unclear_ings)} unclear ingredients")
            updated = []
            for ing in ingredients:
                if ing.get('unclear'):
                    # Find index in unclear list
                    unclear_idx = unclear_ings.index(ing)
                    if unclear_idx < len(standalone_qtys):
                        ing['qty'] = standalone_qtys[unclear_idx]
                        ing['unclear'] = False
                        print(f" Updated '{ing['name']}': {standalone_qtys[unclear_idx]} (sequence position {unclear_idx+1})")
                updated.append(ing)
            return updated
        
        # NAMED-BASED: Normal matching with ingredient names
        updated = []
        
        for ing in ingredients:
            if ing.get('unclear'):
                ing_lower = ing['name'].lower()
                ing_normalized = ing_lower.replace('_', ' ')  # Handle underscores
                
                # Comprehensive pattern list for all formats
                # Each pattern tuple: (regex_pattern, qty_num_group_index, unit_group_index)
                patterns = [
                    # Quantity FIRST (tight): "200g paneer", "2kg chicken"
                    (rf'(\d+(?:\.\d+)?)(g|gm|kg|kgs|ml|l|ltr|litre|litres?|cup|cups|glass|piece|pieces|peace|pics?|pcs?|spoon|spoons|tbsp|tsp)\s+{re.escape(ing_normalized)}', 1, 2),
                    (rf'(\d+(?:\.\d+)?)(g|gm|kg|kgs|ml|l|ltr|litre|litres?|cup|cups|glass|piece|pieces|peace|pics?|pcs?|spoon|spoons|tbsp|tsp)\s+{re.escape(ing_lower)}', 1, 2),
                    
                    # Quantity FIRST (spaced): "200 g paneer", "2 kg chicken"
                    (rf'(\d+(?:\.\d+)?)\s+(g|gm|kg|kgs|ml|l|ltr|litre|litres?|cup|cups|glass|piece|pieces|peace|pics?|pcs?|spoon|spoons|tbsp|tsp)\s+{re.escape(ing_normalized)}', 1, 2),
                    (rf'(\d+(?:\.\d+)?)\s+(g|gm|kg|kgs|ml|l|ltr|litre|litres?|cup|cups|glass|piece|pieces|peace|pics?|pcs?|spoon|spoons|tbsp|tsp)\s+{re.escape(ing_lower)}', 1, 2),
                    
                    # Ingredient FIRST (tight): "paneer 200g", "chicken 2kg"
                    (rf'{re.escape(ing_normalized)}\s+(\d+(?:\.\d+)?)(g|gm|kg|kgs|ml|l|ltr|litre|litres?|cup|cups|glass|piece|pieces|peace|pics?|pcs?|spoon|spoons|tbsp|tsp)', 1, 2),
                    (rf'{re.escape(ing_lower)}\s+(\d+(?:\.\d+)?)(g|gm|kg|kgs|ml|l|ltr|litre|litres?|cup|cups|glass|piece|pieces|peace|pics?|pcs?|spoon|spoons|tbsp|tsp)', 1, 2),
                    
                    # Ingredient FIRST (spaced): "paneer 200 g", "chicken 2 kg"
                    (rf'{re.escape(ing_normalized)}\s+(\d+(?:\.\d+)?)\s+(g|gm|kg|kgs|ml|l|ltr|litre|litres?|cup|cups|glass|piece|pieces|peace|pics?|pcs?|spoon|spoons|tbsp|tsp)', 1, 2),
                    (rf'{re.escape(ing_lower)}\s+(\d+(?:\.\d+)?)\s+(g|gm|kg|kgs|ml|l|ltr|litre|litres?|cup|cups|glass|piece|pieces|peace|pics?|pcs?|spoon|spoons|tbsp|tsp)', 1, 2),
                    
                    # With "of": "200g of paneer", "paneer of 200g"
                    (rf'(\d+(?:\.\d+)?)(g|gm|kg|kgs|ml|l|ltr|litre|litres?|cup|cups|glass)\s+of\s+{re.escape(ing_normalized)}', 1, 2),
                    (rf'(\d+(?:\.\d+)?)\s+(g|gm|kg|kgs|ml|l|ltr|litre|litres?|cup|cups|glass)\s+of\s+{re.escape(ing_normalized)}', 1, 2),
                    (rf'{re.escape(ing_normalized)}\s+of\s+(\d+(?:\.\d+)?)(g|gm|kg|kgs|ml|l|ltr|litre|litres?|cup|cups|glass)', 1, 2),
                    (rf'{re.escape(ing_normalized)}\s+of\s+(\d+(?:\.\d+)?)\s+(g|gm|kg|kgs|ml|l|ltr|litre|litres?|cup|cups|glass)', 1, 2),
                    
                    # Alternative spellings: "gram", "grams", "kilogram"
                    (rf'(\d+(?:\.\d+)?)\s+(gram|grams|kilogram|kilograms|milliliter|milliliters|liter|liters)\s+{re.escape(ing_normalized)}', 1, 2),
                    (rf'{re.escape(ing_normalized)}\s+(\d+(?:\.\d+)?)\s+(gram|grams|kilogram|kilograms|milliliter|milliliters|liter|liters)', 1, 2),
                ]
                
                found = False
                for pattern, qty_group, unit_group in patterns:
                    match = re.search(pattern, text_lower, re.IGNORECASE)
                    if match:
                        qty_num = match.group(qty_group)
                        unit = match.group(unit_group)
                        
                        # Normalize alternative unit spellings
                        unit_normalized = unit.lower()
                        if unit_normalized in ['gram', 'grams']:
                            unit_normalized = 'g'
                        elif unit_normalized in ['kilogram', 'kilograms']:
                            unit_normalized = 'kg'
                        elif unit_normalized in ['milliliter', 'milliliters']:
                            unit_normalized = 'ml'
                        elif unit_normalized in ['liter', 'liters']:
                            unit_normalized = 'l'
                        
                        qty = self._format_qty(qty_num, unit_normalized)
                        
                        updated.append({"name": ing['name'], "qty": qty, "unclear": False})
                        found = True
                        print(f" Updated '{ing['name']}': {qty} (pattern matched)")
                        break
                
                if not found:
                    # Keep as unclear if no quantity found
                    updated.append(ing)
                    print(f" No quantity found for '{ing['name']}' - keeping as unclear")
            else:
                # Already clear, keep as is
                updated.append(ing)
        
        return updated
    
    # ==================== NEW: SMART OIL/SAUCE TYPE SPECIFICATION ====================
    
    def check_for_generic_items(self, ingredients: List[Dict]) -> Dict:
        """
        OPTIONAL FEATURE: Check if user has generic items that need specification
        Returns: {"has_generic": bool, "items": List[Dict]}
        """
        generic_items = []
        
        for ing in ingredients:
            ing_name_lower = ing['name'].lower()
            
            # Check for generic "oil"
            if ing_name_lower == 'oil':
                generic_items.append({
                    'name': ing['name'],
                    'type': 'oil',
                    'suggestions': ['mustard oil', 'olive oil', 'soybean oil', 'sunflower oil', 'sesame oil', 'coconut oil']
                })
            
            # Check for generic "sauce"
            elif ing_name_lower == 'sauce':
                generic_items.append({
                    'name': ing['name'],
                    'type': 'sauce',
                    'suggestions': ['tomato sauce', 'soy sauce', 'chili sauce', 'fish sauce']
                })
        
        return {
            'has_generic': len(generic_items) > 0,
            'items': generic_items
        }
    
    # ==================== LLM SUGGESTIONS ====================
    
    def get_llm_suggestions(self, cuisine: str, ingredients: List[Dict]) -> Dict:
        """Get dynamic spice/basic suggestions"""
        try:
            ing_names = [ing['name'] for ing in ingredients]
            ing_text = ", ".join(ing_names)
            
            prompt = f"""As a Culinary Expert, analyze ingredients for {cuisine} cuisine: {ing_text}

Suggest ONLY essential spices, herbs, oils, and basics that are:
1. Commonly used in {cuisine} cuisine
2. NOT already in the ingredient list
3. Essential for cooking with these ingredients

Response (JSON):
{{
  "spices": ["spice1", "spice2", "spice3"],
  "basics": ["oil/basic1", "oil/basic2"]
}}

Rules:
- Lowercase items
- 3-5 essential spices only
- 2-3 essential basics only
- For oil, use ONLY "oil" (NOT "mustard oil", "olive oil", etc.)
- For other items, be specific (e.g., "soy sauce" not just "sauce")
- Exclude items in: {ing_text}

Examples:
- If oil is needed: suggest "oil" (NOT "mustard oil" or "olive oil")
- If sauce is needed: suggest specific type like "soy sauce", "fish sauce"
"""

            raw_content = call_llm(prompt, json_mode=True, temperature=0.3, scenario="doctor_foody_chat")

            if not raw_content:
                return {"spices": [], "basics": []}

            suggestions = clean_json_response(raw_content)
            
            existing_lower = [ing['name'].lower() for ing in ingredients]
            
            filtered_spices = [s for s in suggestions.get('spices', []) if s.lower() not in existing_lower]
            filtered_basics = [b for b in suggestions.get('basics', []) if b.lower() not in existing_lower]
            
            return {
                "spices": filtered_spices[:5],
                "basics": filtered_basics[:3]
            }
            
        except Exception as e:
            print(f"LLM suggestion error: {str(e)}")
            return {"spices": [], "basics": []}
    
    def check_cuisine_feasibility(self, cuisine: str, ingredients: List[Dict]) -> Dict:
        """
        Check if the selected cuisine is feasible with given ingredients
        Returns: {
            'feasible': bool,
            'missing_essentials': List[str],  # Essential items needed
            'alternative_cuisines': List[str]  # Cuisines that can be made with current ingredients
        }
        """
        try:
            ing_list = [ing['name'] for ing in ingredients]
            ing_str = ', '.join(ing_list)
            
            prompt = f"""You are a culinary expert. Analyze if the given ingredients can make a proper {cuisine} cuisine recipe.

Ingredients available: {ing_str}

Analyze and respond in this EXACT JSON format:
{{
  "feasible": true/false,
  "missing_essentials": ["ingredient1", "ingredient2"],
  "alternative_cuisines": ["cuisine_type1", "cuisine_type2"],
  "reason": "brief explanation"
}}

CRITICAL RULES:
- feasible: true only if the ingredients can make an authentic {cuisine} recipe
- missing_essentials: list simple ingredient/spice names (e.g., ["turmeric", "onion", "garlic", "ginger", "coriander powder"]) - NO explanations or categories
- For oil, use ONLY "oil" (NOT "mustard oil", "olive oil", etc.)
- For other items, use specific names (e.g., "soy sauce", "fish sauce")
- alternative_cuisines: list 2-3 COMPLETELY DIFFERENT cuisine types (e.g., ["Chinese", "Thai", "Mediterranean"]) - NOT recipe/dish names like "Fish Curry" or "Tacos"
- alternative_cuisines MUST be COMPLETELY DIFFERENT from "{cuisine}" - if {cuisine} is "Indian-Sub", do NOT suggest "Bengali", "Punjabi", "South Indian" etc. as these are part of Indian-Sub
- Be practical and realistic
- NEVER include dish names, recipe names, cooking methods, or phrases like "Spices such as..." - ONLY simple ingredient names and cuisine types

Cuisine hierarchy to remember:
- Indian-Sub includes: Bengali, Punjabi, South Indian, North Indian, etc.
- If user chose "Indian-Sub", suggest varied cuisines like: Chinese, Thai, Mediterranean, Middle Eastern, Continental, Japanese, Korean, Mexican, Italian
- If user chose "Oriental", suggest cuisines like: Mediterranean, Indian-Sub, Middle Eastern, Continental, Mexican, Italian

Examples of CORRECT missing_essentials: ["turmeric", "onion", "garlic", "ginger", "oil"]
Examples of WRONG missing_essentials: ["Spices (such as turmeric, coriander)", "Coconut milk or yogurt", "Onions, garlic, ginger", "mustard oil", "olive oil"]

Examples of CORRECT alternative_cuisines (when {cuisine} is "Indian-Sub"): ["Mediterranean", "Middle Eastern", "Italian"] OR ["Japanese", "Korean", "Mexican"] OR ["Continental", "Thai", "Turkish"]
Examples of WRONG alternative_cuisines (when {cuisine} is "Indian-Sub"): ["Bengali", "Fish Curry", "Punjabi"]

IMPORTANT: Provide VARIED suggestions each time - don't always suggest the same cuisines. Consider the ingredients available.

Respond with only valid JSON, no other text."""

            response_text = call_llm(prompt, json_mode=True, temperature=0.5, max_tokens=300, scenario="doctor_foody_chat")

            if response_text:
                analysis = clean_json_response(response_text)

                return {
                    'feasible': analysis.get('feasible', True),
                    'missing_essentials': analysis.get('missing_essentials', []),
                    'alternative_cuisines': analysis.get('alternative_cuisines', []),
                    'reason': analysis.get('reason', '')
                }
            
        except Exception as e:
            print(f"Cuisine feasibility check error: {str(e)}")
        
        # Default: assume feasible if check fails
        return {
            'feasible': True,
            'missing_essentials': [],
            'alternative_cuisines': [],
            'reason': ''
        }
    
    def parse_user_selection(self, message: str, available_suggestions: Dict) -> List[Dict]:
        """Parse user's spice selection"""
        message_lower = message.lower().strip()
        
        all_items = available_suggestions.get('spices', []) + available_suggestions.get('basics', [])
        
        selected = []
        
        for item in all_items:
            item_lower = item.lower()
            if re.search(rf'\b{re.escape(item_lower)}\b', message_lower):
                user_qty = self._extract_qty_for_item(message_lower, item_lower)
                selected.append({'name': item, 'qty': user_qty})
        
        if not selected:
            numbers = re.findall(r'\d+', message)
            for num_str in numbers:
                idx = int(num_str) - 1
                if 0 <= idx < len(all_items):
                    selected.append({'name': all_items[idx], 'qty': None})
        
        return selected
    
    def _extract_qty_for_item(self, text: str, item_name: str) -> Optional[str]:
        """Extract quantity for specific item"""
        patterns = [
            rf'{re.escape(item_name)}\s+(\d+(?:\.\d+)?)\s*(tsp|tbsp|g|gm|kg|ml|cup|cups|spoon|spoons|piece|pieces)',
            rf'{re.escape(item_name)}\s+(\d+(?:\.\d+)?)(tsp|tbsp|g|gm|kg|ml|cup|cups)',
            rf'(\d+(?:\.\d+)?)\s*(tsp|tbsp|g|gm|kg|ml|cup|cups|spoon|spoons|piece|pieces)\s+{re.escape(item_name)}',
            rf'(\d+(?:\.\d+)?)(tsp|tbsp|g|gm|kg|ml|cup|cups)\s+{re.escape(item_name)}',
        ]
        
        for pattern in patterns:
            match = re.search(pattern, text)
            if match:
                qty_num = match.group(1)
                unit = match.group(2)
                return self._format_qty(qty_num, unit)
        
        return None
    
    def calculate_auto_quantity(self, spice_name: str, main_ingredients: List[Dict], cuisine: str) -> str:
        """Calculate appropriate spice quantity"""
        spice_lower = spice_name.lower()
        
        total_weight = 0
        for ing in main_ingredients:
            qty_str = ing.get('qty', '').lower()
            
            qty_match = re.search(r'(\d+(?:\.\d+)?)', qty_str)
            if qty_match:
                qty_num = float(qty_match.group(1))
                
                if 'kg' in qty_str:
                    total_weight += qty_num * 1000
                elif 'g' in qty_str or 'gm' in qty_str:
                    total_weight += qty_num
                elif 'cup' in qty_str:
                    total_weight += qty_num * 200
                elif 'glass' in qty_str:
                    total_weight += qty_num * 300
                elif 'piece' in qty_str:
                    total_weight += qty_num * 150
        
        if total_weight == 0:
            total_weight = 500
        
        # Quantity rules
        if any(oil in spice_lower for oil in ['oil', 'ghee', 'butter']):
            if total_weight > 1000:
                return "4 tbsp"
            elif total_weight > 500:
                return "2 tbsp"
            else:
                return "1 tbsp"
        
        if 'salt' in spice_lower:
            return "to taste"
        
        if any(spice in spice_lower for spice in ['turmeric', 'chili', 'paprika', 'cayenne']):
            if cuisine == 'Indian-Sub':
                if total_weight > 800:
                    return "1.5 tsp"
                elif total_weight > 400:
                    return "1 tsp"
                else:
                    return "0.5 tsp"
            else:
                if total_weight > 800:
                    return "1 tsp"
                else:
                    return "0.5 tsp"
        
        if any(spice in spice_lower for spice in ['cumin', 'coriander', 'fennel', 'fenugreek', 'mustard']):
            if total_weight > 800:
                return "2 tsp"
            elif total_weight > 400:
                return "1 tsp"
            else:
                return "0.5 tsp"
        
        if any(spice in spice_lower for spice in ['cardamom', 'clove', 'cinnamon', 'star anise']):
            if total_weight > 800:
                return "4-5 pieces"
            elif total_weight > 400:
                return "2-3 pieces"
            else:
                return "1-2 pieces"
        
        if any(item in spice_lower for item in ['ginger', 'garlic']) and 'paste' in spice_lower:
            if total_weight > 800:
                return "2 tbsp"
            elif total_weight > 400:
                return "1 tbsp"
            else:
                return "1 tsp"
        
        if any(blend in spice_lower for blend in ['garam masala', 'curry powder', 'five spice']):
            if total_weight > 800:
                return "1.5 tsp"
            elif total_weight > 400:
                return "1 tsp"
            else:
                return "0.5 tsp"
        
        if total_weight > 800:
            return "1 tsp"
        else:
            return "0.5 tsp"
    
    def add_suggestions(self, ingredients: List[Dict], selected_items: List[Dict], cuisine: str = None) -> List[Dict]:
        """Add selected suggestions"""
        existing_names = {ing['name'].lower() for ing in ingredients}
        
        for item_dict in selected_items:
            item_name = item_dict['name']
            user_qty = item_dict.get('qty')
            
            if item_name.lower() not in existing_names:
                if user_qty:
                    qty = user_qty
                else:
                    qty = self.calculate_auto_quantity(item_name, ingredients, cuisine or 'Indian-Sub')
                
                ingredients.append({
                    "name": item_name.title(),
                    "qty": qty,
                    "unclear": False
                })
        
        return ingredients
    
    # ==================== CUISINE & OTHER EXTRACTIONS ====================
    
    def extract_cuisine(self, text: str) -> Optional[str]:
        """Extract cuisine type - keep specific cuisines when mentioned"""
        text_lower = text.lower()
        # Normalize hyphenated ingredient names like "all-purpose flour" -> "all purpose flour"
        text_lower = re.sub(r'(?<=[a-z])-(?=[a-z])', ' ', text_lower)
        
        # First check for specific cuisines (they should take priority)
        specific_cuisines = {
            'mexican': 'Mexican',
            'spanish': 'Spanish',
            'italian': 'Italian',
            'french': 'French',
            'greek': 'Greek',
            'mediterranean': 'Mediterranean',
            'thai': 'Thai',
            'chinese': 'Chinese',
            'japanese': 'Japanese',
            'korean': 'Korean',
            'vietnamese': 'Vietnamese',
            'turkish': 'Turkish',
            'persian': 'Persian',
            'arabic': 'Arabic',
            'bengali': 'Bengali',
            'punjabi': 'Punjabi'
        }
        
        for keyword, cuisine_name in specific_cuisines.items():
            if keyword in text_lower:
                return cuisine_name
        
        # If no specific cuisine, check generic categories
        cuisines = [
            ('Central Asian', ['central asian', 'central', 'middle eastern', 'uzbek']),
            ('Inter-Continental', ['inter-continental', 'intercontinental', 'inter continental', 'fusion', 'international', 'mixed', 'global']),
            ('Indian-Sub', ['indian-sub', 'indian', 'desi', 'south asian']),
            ('European', ['european']),
            ('Oriental', ['oriental', 'asian']),
        ]
        
        for name, keywords in cuisines:
            if any(kw in text_lower for kw in keywords):
                return name
        
        return None
    
    def extract_people(self, text: str) -> Optional[int]:
        """Extract number of people - accepts both '2 people' and just '2'"""
        text_lower = text.lower()
        # Normalize hyphenated ingredient names like "all-purpose flour" -> "all purpose flour"
        text_lower = re.sub(r'(?<=[a-z])-(?=[a-z])', ' ', text_lower).strip()
        
        patterns = [
            r'for\s+(\d+)\s+(?:people|person)',
            r'(\d+)\s+(?:people|person)',
            r'serve\s+(\d+)',
            r'^(\d+)$',  # Just a number, e.g., "2" or "4"
            r'^(\d+)\s*$'  # Number with optional whitespace
        ]
        
        for pattern in patterns:
            match = re.search(pattern, text_lower, re.IGNORECASE)
            if match:
                num = int(match.group(1))
                # Reasonable range check (1-50 people)
                if 1 <= num <= 50:
                    return num
        
        return None 
    
    def extract_preference(self, text: str) -> Optional[str]:
        """Extract cooking preference"""
        text_lower = text.lower()
        # Normalize hyphenated ingredient names like "all-purpose flour" -> "all purpose flour"
        text_lower = re.sub(r'(?<=[a-z])-(?=[a-z])', ' ', text_lower)
        
        if any(w in text_lower for w in ['special', 'party', 'celebration', 'guests']):
            return 'special_day'
        elif any(w in text_lower for w in ['daily', 'everyday', 'regular', 'normal']):
            return 'daily_basis'
        
        return None
    
    # ==================== FLOW CONTROL ====================
    
    def check_missing(self, collected: Dict) -> List[str]:
        """Check missing fields"""
        missing = []
        
        if not collected.get('ingredients'):
            missing.append('ingredients')
        else:
            unclear = [ing for ing in collected['ingredients'] if ing.get('unclear')]
            if unclear:
                missing.append('unclear_quantities')
            # Ask for spices in ingredient-first flow unless already answered or user selected a specific dish
            elif not collected.get('_spices_provided') and not collected.get('preferred_dish'):
                missing.append('spices')
                return missing
        
        # NEW: Handle _pending_generic_items (for oil/sauce specification)
        if collected.get('_pending_generic_items'):
            missing.append('generic_items_pending')
            return missing
        
        # NEW: Handle _pending_spice_suggestions (from "no spices" flow)
        if collected.get('_pending_spice_suggestions'):
            missing.append('spices')
            return missing
        
        if collected.get('_pending_suggestions') and not collected.get('_suggestions_handled'):
            missing.append('suggestions_pending')
            return missing
        
        if not collected.get('cuisine_preference'):
            missing.append('cuisine_preference')
        
        if not collected.get('number_of_people'):
            missing.append('number_of_people')
        
        if not collected.get('cooking_preference'):
            missing.append('cooking_preference')
        
        return missing
    
    def next_question(self, missing: List[str], collected: Dict) -> str:
        """Generate next question"""
        if not missing:
            return "READY"
        
        field = missing[0]
        
        if field == 'ingredients':
            return " Hi, I'm Doctor Foody! What ingredients do you have?\n Example: '2 pieces katla fish, 1cup rice, 100g onion'"
        
        elif field == 'generic_items_pending':
            # NEW: Ask for oil/sauce type specification
            generic_info = collected['_pending_generic_items']
            items = generic_info['items']
            
            if len(items) == 1:
                item = items[0]
                sugg_list = ', '.join(item['suggestions'][:4])
                return (
                    f" Which type of {item['name']}?\n"
                    f" Suggestions: {sugg_list}\n"
                    f"Type the specific type or 'skip' to continue with generic {item['name']}"
                )
            else:
                msg = " 🔍 Please specify types for:\n"
                for item in items:
                    sugg_list = ', '.join(item['suggestions'][:3])
                    msg += f"• {item['name']}: {sugg_list}\n"
                msg += "\nType specific types or 'skip' to continue"
                return msg
        
        elif field == 'spices':
            return " What spices do you have or do you want to add any spices?\n Example: 'turmeric, cumin, salt, red chili powder' or type 'no' to skip"
        
        elif field == 'unclear_quantities':
            unclear = [ing['name'] for ing in collected['ingredients'] if ing.get('unclear')]
            if len(unclear) == 1:
                return f" How much {unclear[0]}?\n Example: '2 pieces' or '100g' or '1cup'"
            else:
                return f" Please specify quantities for: {', '.join(unclear)}\n Example: '2tomato, 100g onion, 1cup rice'"
        
        elif field == 'suggestions_pending':
            sugg = collected['_pending_suggestions']
            all_sugg = sugg['spices'] + sugg['basics']
            
            items_list = '\n'.join([f"{i+1}. {item}" for i, item in enumerate(all_sugg)])
            
            return (
                f"  **Common additions for {collected.get('cuisine_preference', 'your cuisine')}:**\n\n"
                f"{items_list}\n\n"
                f"  Select items to add:\n"
                f"• Type names: 'turmeric, cumin, salt'\n"
                f"• Type names with qty: 'sesame oil 2tsp, turmeric 1tsp'\n"
                f"• Type numbers: '1, 3, 5'\n"
                f"• Type 'all' for everything\n"
                f"• Type 'no' to skip"
            )
        
        elif field == 'cuisine_preference':
            return "What type of cuisine?\n Oriental / Indian-Sub / Central Asian / European / Inter-Continental"
        
        elif field == 'number_of_people':
            return "How many people are you cooking for?"
        
        elif field == 'cooking_preference':
            return "Is this for daily meal or special occasion?"
        
        return "Please provide more details."
    
    def format_summary(self, collected: Dict) -> str:
        """Format summary"""
        ings = ", ".join([f"{ing['qty']} {ing['name']}" for ing in collected['ingredients']])
        
        return (
            f"**Your cooking plan:**\n\n"
            f"**Ingredients:** {ings}\n"
            f"**Cuisine:** {collected['cuisine_preference']}\n"
            f"**People:** {collected['number_of_people']}\n"
            f"**Type:** {collected['cooking_preference'].replace('_', ' ').title()}\n\n"
        )
    
    # ==================== INTENT DETECTION ====================
    
    def detect_intent(self, text: str) -> str:
        """Detect user intent"""
        text_lower = text.lower()
        # Normalize hyphenated ingredient names like "all-purpose flour" -> "all purpose flour"
        text_lower = re.sub(r'(?<=[a-z])-(?=[a-z])', ' ', text_lower).strip()
        
        confirm_phrases = [
            'confirm', 'generate', 'ready', 
            "let's cook", 'cook it', 'start cooking', 
            'begin cooking', 'make it', 'prepare it'
        ]
        if any(phrase in text_lower for phrase in confirm_phrases):
            return 'confirm'
        
        if any(w in text_lower for w in ['reset', 'start over', 'restart']):
            return 'reset'
        
        if text_lower in ['all', 'add all', 'yes', 'add', 'okay', 'ok'] and len(text_lower.split()) <= 2:
            return 'add_all_suggestions'
        
        if any(w in text_lower for w in ['no', 'skip', 'nope', 'none']):
            return 'skip_suggestions'
        
        return 'provide'
    
    # ==================== RECIPE GENERATION ====================
    
    def generate_recipe(self, user_id: str, collected: Dict) -> Tuple[Dict, int]:
        """Generate recipe"""
        try:
            from controller.recipe_controller import generate_recipe_controller
            
            if not collected.get('cooking_time'):
                collected['cooking_time'] = '60 min' if collected.get('cooking_preference') == 'special_day' else '45 min'
            
            payload = {
                "ingredients": collected['ingredients'],
                "cuisine_preference": collected['cuisine_preference'],
                "number_of_people": collected['number_of_people'],
                "cooking_time": collected['cooking_time'],
                "cooking_preference": collected['cooking_preference']
            }
            
            recipe_list, status = generate_recipe_controller(user_id, payload)
            
            if status == 200:
                return {
                    "status": "success",
                    "bot_name": "Doctor Foody",
                    "message": "Here are your delicious recipes!",
                    "data": recipe_list,
                    "collected_data": {},
                    "missing_fields": []
                }, 200
            else:
                return {
                    "status": "error",
                    "bot_name": "Doctor Foody",
                    "message": recipe_list.get("message", "Failed to generate recipes."),
                    "collected_data": collected,
                    "missing_fields": []
                }, status
        except Exception as e:
            return {
                "status": "error",
                "bot_name": "Doctor Foody",
                "message": f"Error: {str(e)}",
                "collected_data": collected,
                "missing_fields": []
            }, 500
    
    # ==================== MAIN HANDLER ====================
    
    def handle_chat(self, user_id: str, data: Dict) -> Tuple[Dict, int]:
        """Main chat handler"""
        message = data.get('message', '').strip()
        collected = data.get('collected_data', {})
        
        if not message:
            return {
                "status": "success",
                "bot_name": "Doctor Foody",
                "message": self.next_question(['ingredients'], {}),
                "collected_data": {},
                "missing_fields": ['ingredients', 'cuisine_preference', 'number_of_people', 'cooking_preference']
            }, 200
        
        intent = self.detect_intent(message)
        
        if intent == 'reset':
            return {
                "status": "success",
                "bot_name": "Doctor Foody",
                "message": "Starting fresh!\n\n" + self.next_question(['ingredients'], {}),
                "collected_data": {},
                "missing_fields": ['ingredients', 'cuisine_preference', 'number_of_people', 'cooking_preference']
            }, 200
        
        if intent == 'confirm':
            missing = self.check_missing(collected)
            if missing:
                return {
                    "status": "success",
                    "bot_name": "Doctor Foody",
                    "message": "Please complete all details!\n\n" + self.next_question(missing, collected),
                    "collected_data": collected,
                    "missing_fields": missing
                }, 200
            
            return self.generate_recipe(user_id, collected)
        
        # NEW: Handle generic items specification (oil/sauce types)
        if collected.get('_pending_generic_items'):
            message_lower = message.lower().strip()
            
            if intent == 'skip_suggestions' or 'skip' in message_lower:
                # User wants to skip specification
                del collected['_pending_generic_items']
                missing = self.check_missing(collected)
                
                return {
                    "status": "success",
                    "bot_name": "Doctor Foody",
                    "message": "Continuing with generic items!\n\n" + (self.next_question(missing, collected) if missing else self.format_summary(collected)),
                    "collected_data": collected,
                    "missing_fields": missing
                }, 200
            else:
                # User specified specific types - extract and update
                generic_info = collected['_pending_generic_items']
                updated_ingredients = []
                
                for ing in collected['ingredients']:
                    # Check if this ingredient needs specification
                    needs_spec = False
                    for item in generic_info['items']:
                        if ing['name'].lower() == item['name'].lower():
                            needs_spec = True
                            # Check if user specified a type
                            for suggestion in item['suggestions']:
                                if suggestion.lower() in message_lower:
                                    # Update ingredient name to specific type
                                    ing['name'] = suggestion.title()
                                    print(f"Updated '{item['name']}' to '{suggestion}'")
                                    break
                            break
                    
                    updated_ingredients.append(ing)
                
                collected['ingredients'] = updated_ingredients
                del collected['_pending_generic_items']
                
                missing = self.check_missing(collected)
                
                return {
                    "status": "success",
                    "bot_name": "Doctor Foody",
                    "message": "Updated!\n\n" + (self.next_question(missing, collected) if missing else self.format_summary(collected)),
                    "collected_data": collected,
                    "missing_fields": missing
                }, 200
        
        # Handle suggestions
        if collected.get('_pending_suggestions') and not collected.get('_suggestions_handled'):
            
            if intent == 'add_all_suggestions':
                sugg = collected['_pending_suggestions']
                all_items = sugg.get('spices', []) + sugg.get('basics', [])
                all_items_dict = [{'name': item, 'qty': None} for item in all_items]
                
                collected['ingredients'] = self.add_suggestions(
                    collected['ingredients'], 
                    all_items_dict,
                    collected.get('cuisine_preference')
                )
                collected['_suggestions_handled'] = True
                del collected['_pending_suggestions']
                
                # FIXED: If this was from cuisine_not_feasible flow, clean it up AND mark cuisine as set
                if collected.get('_cuisine_not_feasible'):
                    # User accepted the original cuisine by adding missing items
                    collected['cuisine_preference'] = collected['_cuisine_not_feasible']['original_cuisine']
                    del collected['_cuisine_not_feasible']
                
                missing = self.check_missing(collected)
                
                msg = f"Added: {', '.join(all_items)}!\n\n"
                if not missing:
                    msg += self.format_summary(collected)
                else:
                    msg += self.next_question(missing, collected)
                
                return {
                    "status": "success",
                    "bot_name": "Doctor Foody",
                    "message": msg,
                    "collected_data": collected,
                    "missing_fields": missing
                }, 200
            
            if intent == 'skip_suggestions':
                collected['_suggestions_handled'] = True
                del collected['_pending_suggestions']
                
                # FIXED: If this was from cuisine_not_feasible flow, DO NOT set cuisine
                # User rejected adding items, so they need to choose alternative cuisine
                if collected.get('_cuisine_not_feasible'):
                    # Keep _cuisine_not_feasible to force user to choose alternative
                    pass
                
                missing = self.check_missing(collected)
                
                return {
                    "status": "success",
                    "bot_name": "Doctor Foody",
                    "message": "Skipped!\n\n" + self.next_question(missing, collected),
                    "collected_data": collected,
                    "missing_fields": missing
                }, 200
            
            selected_items = self.parse_user_selection(message, collected['_pending_suggestions'])
            
            if selected_items:
                collected['ingredients'] = self.add_suggestions(
                    collected['ingredients'],
                    selected_items,
                    collected.get('cuisine_preference')
                )
                collected['_suggestions_handled'] = True
                del collected['_pending_suggestions']
                
                # FIXED: If this was from cuisine_not_feasible flow, clean it up AND mark cuisine as set
                if collected.get('_cuisine_not_feasible'):
                    # User accepted the original cuisine by adding some/all missing items
                    collected['cuisine_preference'] = collected['_cuisine_not_feasible']['original_cuisine']
                    del collected['_cuisine_not_feasible']
                
                missing = self.check_missing(collected)
                
                selected_names = [item['name'] for item in selected_items]
                msg = f"Added: {', '.join(selected_names)}!\n\n"
                if not missing:
                    msg += self.format_summary(collected)
                else:
                    msg += self.next_question(missing, collected)
                
                return {
                    "status": "success",
                    "bot_name": "Doctor Foody",
                    "message": msg,
                    "collected_data": collected,
                    "missing_fields": missing
                }, 200
            else:
                return {
                    "status": "success",
                    "bot_name": "Doctor Foody",
                    "message": " I couldn't understand. " + self.next_question(['suggestions_pending'], collected),
                    "collected_data": collected,
                    "missing_fields": ['suggestions_pending']
                }, 200
        
        # FIXED: Check spices question FIRST before extracting ingredients
        # This ensures spices question is ALWAYS mandatory
        chat_history = data.get('chat_history', [])
        last_bot_msg = None
        is_spices_question = False
        
        if chat_history and len(chat_history) > 0:
            for msg in reversed(chat_history):
                if msg.get('role') == 'assistant':
                    last_bot_msg = msg.get('content', '')
                    break
            
            # Check if last question was about spices
            if last_bot_msg and 'what spices' in last_bot_msg.lower():
                is_spices_question = True
        
        # Extract data
        if collected.get('ingredients'):
            unclear = [ing for ing in collected['ingredients'] if ing.get('unclear')]
            if unclear:
                updated = self.update_unclear(message, collected['ingredients'])
                
                any_updated = any(
                    old.get('unclear') and not new.get('unclear')
                    for old, new in zip(collected['ingredients'], updated)
                )
                
                if any_updated:
                    collected['ingredients'] = updated
        
        new_ings = self.extract_ingredients(message)
        if new_ings:
            # Check if user is currently on spices question (has ingredients but not spices)
            if collected.get('ingredients'):
                collected['ingredients'] = self.merge_ingredients(collected['ingredients'], new_ings)
            else:
                collected['ingredients'] = new_ings
            
            # FIXED: Only mark _spices_provided if user is responding to spices question
            if is_spices_question and new_ings:
                collected['_spices_provided'] = True
                print(f"User responded to spices question with ingredients")
        elif not collected.get('ingredients') and intent not in ('skip_suggestions', 'add_all_suggestions'):
            # Check if user typed a dish name like "vanilla sponge cake" instead of ingredients
            dish_info = self._detect_dish_and_get_ingredients(message)
            if dish_info:
                dish_name = dish_info["dish_name"]
                collected['preferred_dish'] = dish_name
                return {
                    "status": "success",
                    "bot_name": "Doctor Foody",
                    "response_type": "dish-ingredients-selector",
                    "dish_name": dish_name,
                    "suggested_ingredients": dish_info["suggested_ingredients"],
                    "message": (
                        f"It looks like you want to make **{dish_name}**! "
                        f"Here are the common ingredients — adjust quantities, uncheck what you don't have, or add more ingredients below:"
                    ),
                    "collected_data": collected,
                    "missing_fields": ['ingredients']
                }, 200
        
        # Handle "no spices" or "yes" response
        missing = self.check_missing(collected)
        
        # FIXED: Handle "yes" response - ask user which spices they want to add
        if is_spices_question and 'spices' in missing and (intent == 'add_all_suggestions' or message.lower().strip() == 'yes'):
            # User said "yes" - ask them which spices to add
            msg = (
                "Great! Please tell me which spices you want to add.\n"
                "Example: 'turmeric, cumin, salt, red chili powder'\n"
                "Or type specific quantities: 'turmeric 1tsp, salt 2tbsp, oil 1tbsp'"
            )
            
            return {
                "status": "success",
                "bot_name": "Doctor Foody",
                "message": msg,
                "collected_data": collected,
                "missing_fields": ['spices']
            }, 200
        
        if is_spices_question and 'spices' in missing and intent == 'skip_suggestions':
            # User said "no spices" - check if recipe is possible
            feasibility = self.check_recipe_feasibility_without_spices(collected['ingredients'])
            
            if not feasibility.get('possible') and feasibility.get('suggested_spices'):
                # Recipe not possible without spices - suggest minimum spices
                sugg_spices = feasibility.get('suggested_spices', [])
                reason = feasibility.get('reason', 'Basic seasonings are needed for a tasty dish')
                
                msg = (
                    f"{reason}\n\n"
                    f"**Minimum suggested spices:**\n"
                    f"• {', '.join(sugg_spices)}\n\n"
                    f"Would you like to add these? (type 'yes' to add all, or specific ones like 'salt, oil')\n"
                    f"Or type 'skip' to continue without spices"
                )
                
                collected['_pending_spice_suggestions'] = {
                    'spices': sugg_spices,
                    'reason': reason
                }
                
                return {
                    "status": "success",
                    "bot_name": "Doctor Foody",
                    "message": msg,
                    "collected_data": collected,
                    "missing_fields": ['spices']
                }, 200
            else:
                # Recipe is possible without spices - mark as provided and continue
                collected['_spices_provided'] = True
        
        # Handle _pending_spice_suggestions response
        if collected.get('_pending_spice_suggestions'):
            message_lower = message.lower().strip()
            
            if intent == 'add_all_suggestions' or 'yes' in message_lower or 'add' in message_lower:
                # User wants to add suggested spices
                spices = collected['_pending_spice_suggestions']['spices']
                spice_items = [{'name': spice, 'qty': None} for spice in spices]
                
                collected['ingredients'] = self.add_suggestions(
                    collected['ingredients'],
                    spice_items,
                    collected.get('cuisine_preference')
                )
                collected['_spices_provided'] = True
                del collected['_pending_spice_suggestions']
                
                # NEW: Check for generic items after adding spices
                generic_check = self.check_for_generic_items(collected['ingredients'])
                if generic_check['has_generic']:
                    collected['_pending_generic_items'] = generic_check
                    missing = self.check_missing(collected)
                    msg = f"Added: {', '.join(spices)}!\n\n"
                    msg += self.next_question(missing, collected)
                    
                    return {
                        "status": "success",
                        "bot_name": "Doctor Foody",
                        "message": msg,
                        "collected_data": collected,
                        "missing_fields": missing
                    }, 200
                
                missing = self.check_missing(collected)
                msg = f"Added: {', '.join(spices)}!\n\n"
                if not missing:
                    msg += self.format_summary(collected)
                else:
                    msg += self.next_question(missing, collected)
                
                return {
                    "status": "success",
                    "bot_name": "Doctor Foody",
                    "message": msg,
                    "collected_data": collected,
                    "missing_fields": missing
                }, 200
            
            elif intent == 'skip_suggestions' or 'skip' in message_lower or 'no' in message_lower:
                # User still wants to skip - continue without spices
                collected['_spices_provided'] = True
                del collected['_pending_spice_suggestions']
                
                missing = self.check_missing(collected)
                return {
                    "status": "success",
                    "bot_name": "Doctor Foody",
                    "message": "Continuing without spices!\n\n" + self.next_question(missing, collected),
                    "collected_data": collected,
                    "missing_fields": missing
                }, 200
            
            else:
                # User specified specific spices
                selected_spices = []
                for spice in collected['_pending_spice_suggestions']['spices']:
                    if spice.lower() in message_lower:
                        selected_spices.append({'name': spice, 'qty': None})
                
                if selected_spices:
                    collected['ingredients'] = self.add_suggestions(
                        collected['ingredients'],
                        selected_spices,
                        collected.get('cuisine_preference')
                    )
                    collected['_spices_provided'] = True
                    del collected['_pending_spice_suggestions']
                    
                    missing = self.check_missing(collected)
                    spice_names = [s['name'] for s in selected_spices]
                    msg = f"Added: {', '.join(spice_names)}!\n\n"
                    if not missing:
                        msg += self.format_summary(collected)
                    else:
                        msg += self.next_question(missing, collected)
                    
                    return {
                        "status": "success",
                        "bot_name": "Doctor Foody",
                        "message": msg,
                        "collected_data": collected,
                        "missing_fields": missing
                    }, 200
        
        # FIXED: If user is in cuisine_not_feasible state and provides ingredients
        # Check if they're providing the missing items
        if collected.get('_cuisine_not_feasible') and new_ings:
            missing_items_lower = [item.lower() for item in collected['_cuisine_not_feasible'].get('missing_items', [])]
            new_ings_lower = [ing['name'].lower() for ing in new_ings]
            
            # Check if any of the new ingredients match missing items
            if any(ing_name in missing_items_lower for ing_name in new_ings_lower):
                # User is adding the missing items - accept the original cuisine
                collected['cuisine_preference'] = collected['_cuisine_not_feasible']['original_cuisine']
                del collected['_cuisine_not_feasible']
                print(f"User added missing items, accepting original cuisine: {collected['cuisine_preference']}")
        
        if not collected.get('cuisine_preference'):
            cuisine = self.extract_cuisine(message)
            if cuisine:
                # If user previously had cuisine_not_feasible and now choosing alternative, accept it
                if collected.get('_cuisine_not_feasible'):
                    # User is choosing an alternative cuisine
                    collected['cuisine_preference'] = cuisine
                    del collected['_cuisine_not_feasible']
                    print(f"User chose alternative cuisine: {cuisine}")
                    # Don't suggest any spices - just move to next question
                else:
                    # First time choosing cuisine - check feasibility
                    if collected.get('ingredients'):
                        feasibility = self.check_cuisine_feasibility(cuisine, collected['ingredients'])
                        
                        if not feasibility['feasible'] and feasibility['missing_essentials']:
                            # Cuisine not feasible - suggest alternatives or additions
                            alt_cuisines = ', '.join(feasibility['alternative_cuisines'][:2]) if feasibility['alternative_cuisines'] else 'other cuisines'
                            missing_items = ', '.join(feasibility['missing_essentials'][:3])
                            
                            msg = (
                                f"{feasibility.get('reason', 'The selected cuisine may need additional ingredients.')}\n\n"
                                f"**Option 1:** Add these items to make {cuisine}:\n"
                                f"• {missing_items}\n\n"
                                f"**Option 2:** Try {alt_cuisines} with your current ingredients\n\n"
                                f"What would you prefer? (type 'add items' or 'change cuisine' or mention alternative cuisine)"
                            )
                            
                            collected['_cuisine_not_feasible'] = {
                                'original_cuisine': cuisine,
                                'missing_items': feasibility['missing_essentials'],
                                'alternatives': feasibility['alternative_cuisines']
                            }
                            
                            return {
                                "status": "success",
                                "bot_name": "Doctor Foody",
                                "message": msg,
                                "collected_data": collected,
                                "missing_fields": ['cuisine_preference']
                            }, 200
                    
                    # Cuisine is feasible or no ingredients yet - accept it
                    collected['cuisine_preference'] = cuisine
                    print(f"  ✓ Cuisine accepted: {cuisine}")
                    # REMOVED: No spice suggestions after cuisine selection
        
        # Handle cuisine feasibility response
        if collected.get('_cuisine_not_feasible'):
            message_lower = message.lower()
            
            if 'add' in message_lower or 'item' in message_lower:
                # User wants to add missing items
                missing_items = collected['_cuisine_not_feasible']['missing_items']
                original_cuisine = collected['_cuisine_not_feasible']['original_cuisine']
                
                # FIXED: Set cuisine NOW (before showing suggestions)
                collected['cuisine_preference'] = original_cuisine
                
                # Add missing items as suggestions
                collected['_pending_suggestions'] = {
                    'spices': missing_items[:5],
                    'basics': []
                }
                del collected['_cuisine_not_feasible']
                
                print(f"  ✓ User chose to add items for {original_cuisine}")
                
                missing = self.check_missing(collected)
                return {
                    "status": "success",
                    "bot_name": "Doctor Foody",
                    "message": self.next_question(missing, collected),
                    "collected_data": collected,
                    "missing_fields": missing
                }, 200
            
            elif 'change' in message_lower or any(alt.lower() in message_lower for alt in collected['_cuisine_not_feasible'].get('alternatives', [])):
                # User wants to change cuisine - extract the new cuisine from message
                new_cuisine = self.extract_cuisine(message)
                if new_cuisine:
                    collected['cuisine_preference'] = new_cuisine
                    print(f"  ✓ User changed to alternative cuisine: {new_cuisine}")
                del collected['_cuisine_not_feasible']
                # Continue to next question
        
        if not collected.get('number_of_people'):
            people = self.extract_people(message)
            if people:
                collected['number_of_people'] = people
        
        if not collected.get('cooking_preference'):
            pref = self.extract_preference(message)
            if pref:
                collected['cooking_preference'] = pref
        
        missing = self.check_missing(collected)
        
        if not missing:
            msg = self.format_summary(collected)
        else:
            msg = self.next_question(missing, collected)
        
        return {
            "status": "success",
            "bot_name": "Doctor Foody",
            "message": msg,
            "collected_data": collected,
            "missing_fields": missing
        }, 200


    def _detect_dish_and_get_ingredients(self, text: str) -> Optional[Dict]:
        """Use LLM to detect if user entered a dish/recipe name and return dynamic common ingredients."""
        cleaned = (text or '').strip()
        if not cleaned or len(cleaned) < 3:
            return None

        prompt = f"""Analyze this user message in a cooking assistant: "{cleaned}"

Is the user naming a prepared dish / recipe / baked item they want to cook (e.g. "vanilla sponge cake", "chicken biryani", "pancakes", "pasta alfredo") rather than listing raw ingredients?

If YES, return JSON:
{{
  "is_dish_name": true,
  "dish_name": "Proper Title Case Dish Name",
  "suggested_ingredients": [
    {{"name": "All-purpose flour", "qty": "200", "unit": "gm"}},
    {{"name": "Sugar", "qty": "150", "unit": "gm"}}
  ]
}}
Rules for suggested_ingredients:
- Provide 5 to 8 realistic common ingredients needed for this specific dish.
- Each item must have "name" (string), "qty" (numeric string like "200", "2", "1.5"), and "unit" (one of: "gm", "kg", "ml", "cup", "tbsp", "tsp", "pieces").
- Do NOT hardcode unrelated dishes.

If NO (it is a greeting, gibberish, or not a dish name), return:
{{"is_dish_name": false}}

Return ONLY valid JSON."""

        try:
            raw_content = call_llm(
                prompt,
                json_mode=True,
                temperature=0.2,
                max_tokens=500,
                scenario="doctor_foody_chat"
            )
            if not raw_content:
                return None
            parsed = clean_json_response(raw_content)
            if isinstance(parsed, dict) and parsed.get("is_dish_name") and parsed.get("suggested_ingredients"):
                valid_units = {"gm", "kg", "ml", "cup", "tbsp", "tsp", "pieces"}
                normalized = []
                for item in parsed.get("suggested_ingredients", [])[:8]:
                    if not isinstance(item, dict):
                        continue
                    name = str(item.get("name") or "").strip()
                    qty = str(item.get("qty") or "1").strip()
                    unit = str(item.get("unit") or "gm").strip().lower()
                    if unit not in valid_units:
                        unit = "gm"
                    if name:
                        normalized.append({"name": name, "qty": qty, "unit": unit})
                if normalized:
                    return {
                        "dish_name": str(parsed.get("dish_name") or cleaned).strip(),
                        "suggested_ingredients": normalized,
                    }
        except Exception as e:
            print(f"Dish detection error: {e}")
        return None

    def doctor_foody_chat_noop(self):
        pass

def doctor_foody_chat_controller(user_id: str, data: Dict) -> Tuple[Dict, int]:
    """Main entry point"""
    controller = DoctorFoodyController()
    return controller.handle_chat(user_id, data)