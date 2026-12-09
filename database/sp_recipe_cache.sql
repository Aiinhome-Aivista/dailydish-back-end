-- ============================================================================
-- DailyDish: Existing Table Update + Stored Procedures for Recipe Cache
-- Run this script manually in your MySQL database.
-- ============================================================================

-- 1. Add full_details column to existing saved_recipes table (no new table)
ALTER TABLE saved_recipes
ADD COLUMN full_details LONGTEXT NULL AFTER cooking_time;

-- Optional performance indexes (skip if already created)
-- CREATE INDEX idx_saved_recipes_user_menu ON saved_recipes (user_id, menu_name);
-- CREATE INDEX idx_saved_meals_user_menu ON saved_meals (user_id, menu_name);
-- CREATE INDEX idx_generated_recipes_user_id ON generated_recipes (user_id, id);

DELIMITER $$

-- 2. Fetch cached full_details + latest resolved image_url + latest generated_recipes row
DROP PROCEDURE IF EXISTS sp_get_cached_recipe_details $$
CREATE PROCEDURE sp_get_cached_recipe_details(
    IN p_user_id VARCHAR(255),
    IN p_menu_name VARCHAR(255)
)
BEGIN
    DECLARE v_saved_meal_details LONGTEXT DEFAULT NULL;
    DECLARE v_saved_recipe_details LONGTEXT DEFAULT NULL;
    DECLARE v_generated_id INT DEFAULT NULL;
    DECLARE v_generated_list LONGTEXT DEFAULT NULL;
    DECLARE v_resolved_image VARCHAR(500) DEFAULT NULL;
    DECLARE v_is_saved TINYINT(1) DEFAULT 0;
    DECLARE v_is_in_meal_plan TINYINT(1) DEFAULT 0;

    -- Priority 1: saved_meals.full_details
    SELECT full_details
      INTO v_saved_meal_details
      FROM saved_meals
     WHERE user_id = p_user_id
       AND menu_name = p_menu_name
       AND full_details IS NOT NULL
       AND full_details != ''
     ORDER BY saved_at DESC
     LIMIT 1;

    -- Priority 2: saved_recipes.full_details
    SELECT full_details
      INTO v_saved_recipe_details
      FROM saved_recipes
     WHERE user_id = p_user_id
       AND menu_name = p_menu_name
       AND full_details IS NOT NULL
       AND full_details != ''
     ORDER BY saved_at DESC
     LIMIT 1;

    -- Priority 3: latest generated_recipes row (for My Dish /ai-menu cache)
    SELECT id, recipe_list
      INTO v_generated_id, v_generated_list
      FROM generated_recipes
     WHERE user_id = p_user_id
     ORDER BY id DESC
     LIMIT 1;

    -- Latest uploaded/saved image (community_posts > saved_recipes)
    SELECT COALESCE(
        (SELECT cp.image_url
           FROM community_posts cp
           JOIN saved_meals sm ON sm.id = cp.meal_id
          WHERE cp.user_id = p_user_id
            AND sm.menu_name = p_menu_name
            AND cp.image_url IS NOT NULL
            AND cp.image_url != ''
          ORDER BY cp.created_at DESC
          LIMIT 1),
        (SELECT sr.image_url
           FROM saved_recipes sr
          WHERE sr.user_id = p_user_id
            AND sr.menu_name = p_menu_name
            AND sr.image_url IS NOT NULL
            AND sr.image_url != ''
          ORDER BY sr.saved_at DESC
          LIMIT 1)
    ) INTO v_resolved_image;

    SET v_is_saved = EXISTS(
        SELECT 1 FROM saved_recipes
         WHERE user_id = p_user_id AND menu_name = p_menu_name
    );
    SET v_is_in_meal_plan = EXISTS(
        SELECT 1 FROM saved_meals
         WHERE user_id = p_user_id AND menu_name = p_menu_name
    );

    SELECT
        v_saved_meal_details   AS saved_meal_details,
        v_saved_recipe_details AS saved_recipe_details,
        v_generated_id         AS generated_id,
        v_generated_list       AS generated_list,
        v_resolved_image       AS resolved_image,
        v_is_saved             AS is_saved,
        v_is_in_meal_plan      AS is_in_meal_plan;
END $$


-- 3. Update full_details across all 3 existing tables in one SP call
DROP PROCEDURE IF EXISTS sp_save_recipe_details_cache $$
CREATE PROCEDURE sp_save_recipe_details_cache(
    IN p_user_id VARCHAR(255),
    IN p_menu_name VARCHAR(255),
    IN p_full_details LONGTEXT,
    IN p_generated_id INT,
    IN p_updated_recipe_list LONGTEXT
)
BEGIN
    IF p_generated_id IS NOT NULL AND p_generated_id > 0 AND p_updated_recipe_list IS NOT NULL THEN
        UPDATE generated_recipes
           SET recipe_list = p_updated_recipe_list
         WHERE id = p_generated_id
           AND user_id = p_user_id;
    END IF;

    UPDATE saved_recipes
       SET full_details = p_full_details
     WHERE user_id = p_user_id
       AND menu_name = p_menu_name;

    UPDATE saved_meals
       SET full_details = p_full_details
     WHERE user_id = p_user_id
       AND menu_name = p_menu_name;
END $$


-- 4. Save recipe into saved_recipes (with full_details if available)
DROP PROCEDURE IF EXISTS sp_save_user_recipe $$
CREATE PROCEDURE sp_save_user_recipe(
    IN p_user_id VARCHAR(255),
    IN p_menu_name VARCHAR(255),
    IN p_image_url VARCHAR(500),
    IN p_description TEXT,
    IN p_cooking_time VARCHAR(100),
    IN p_full_details LONGTEXT
)
BEGIN
    DECLARE v_ingredients LONGTEXT DEFAULT NULL;
    DECLARE v_cuisine VARCHAR(100) DEFAULT NULL;
    DECLARE v_people INT DEFAULT NULL;
    DECLARE v_existing_details LONGTEXT DEFAULT NULL;

    SELECT ingredients, cuisine_preference, number_of_people
      INTO v_ingredients, v_cuisine, v_people
      FROM user_queries
     WHERE user_id = p_user_id
     ORDER BY created_at DESC
     LIMIT 1;

    IF v_ingredients IS NULL THEN
        SIGNAL SQLSTATE '45000'
            SET MESSAGE_TEXT = 'NO_BASE_QUERY';
    END IF;

    SET v_existing_details = p_full_details;
    IF v_existing_details IS NULL OR v_existing_details = '' THEN
        SELECT full_details
          INTO v_existing_details
          FROM saved_meals
         WHERE user_id = p_user_id
           AND menu_name = p_menu_name
           AND full_details IS NOT NULL
           AND full_details != ''
         ORDER BY saved_at DESC
         LIMIT 1;
    END IF;

    INSERT INTO saved_recipes
        (user_id, menu_name, image_url, description, cooking_time, full_details, ingredients, cuisine_preference, number_of_people)
    VALUES
        (p_user_id, p_menu_name, p_image_url, p_description, p_cooking_time, v_existing_details, v_ingredients, v_cuisine, v_people);
END $$


-- 5. Fetch saved_recipes with resolved community/saved images & full_details
DROP PROCEDURE IF EXISTS sp_get_saved_recipes_with_images $$
CREATE PROCEDURE sp_get_saved_recipes_with_images(
    IN p_user_id VARCHAR(255)
)
BEGIN
    SELECT sr.id,
           sr.menu_name,
           COALESCE(
               (SELECT cp.image_url
                  FROM community_posts cp
                  JOIN saved_meals sm ON sm.id = cp.meal_id
                 WHERE cp.user_id = sr.user_id
                   AND sm.menu_name = sr.menu_name
                   AND cp.image_url IS NOT NULL
                   AND cp.image_url != ''
                 ORDER BY cp.created_at DESC
                 LIMIT 1),
               sr.image_url
           ) AS image_url,
           sr.description,
           sr.cooking_time,
           sr.full_details,
           sr.ingredients,
           sr.cuisine_preference,
           sr.number_of_people,
           sr.saved_at
      FROM saved_recipes sr
     WHERE sr.user_id = p_user_id
     ORDER BY sr.saved_at DESC;
END $$


-- 6. Fetch ALL generated_recipes rows + saved/meal_plan status + community images
DROP PROCEDURE IF EXISTS sp_get_latest_generated_recipes $$
CREATE PROCEDURE sp_get_latest_generated_recipes(
    IN p_user_id VARCHAR(255)
)
BEGIN
    -- Result 1: All generated_recipes rows for user (newest first)
    SELECT id, ingredients, cuisine_preference, number_of_people, cooking_time, cooking_preference, recipe_list
      FROM generated_recipes
     WHERE user_id = p_user_id
     ORDER BY id DESC;

    -- Result 2: Saved recipe names for user
    SELECT menu_name
      FROM saved_recipes
     WHERE user_id = p_user_id;

    -- Result 3: Meal plan recipe names for user
    SELECT menu_name
      FROM saved_meals
     WHERE user_id = p_user_id;

    -- Result 4: Community uploaded images for user's meals
    SELECT sm.menu_name, cp.image_url
      FROM community_posts cp
      JOIN saved_meals sm ON sm.id = cp.meal_id
     WHERE cp.user_id = p_user_id
       AND cp.image_url IS NOT NULL
       AND cp.image_url != ''
     ORDER BY cp.created_at DESC;
END $$


-- 7. Update recipe_list JSON in generated_recipes after sequential image generation
DROP PROCEDURE IF EXISTS sp_update_generated_recipe_image $$
CREATE PROCEDURE sp_update_generated_recipe_image(
    IN p_user_id VARCHAR(255),
    IN p_generated_id INT,
    IN p_updated_recipe_list LONGTEXT
)
BEGIN
    UPDATE generated_recipes
       SET recipe_list = p_updated_recipe_list
     WHERE id = p_generated_id
       AND user_id = p_user_id;
END $$


-- 8. Delete a single dish (or whole batch) from generated_recipes
DROP PROCEDURE IF EXISTS sp_delete_generated_recipe $$
CREATE PROCEDURE sp_delete_generated_recipe(
    IN p_user_id VARCHAR(255),
    IN p_generated_id INT,
    IN p_updated_recipe_list LONGTEXT,
    IN p_delete_row TINYINT(1)
)
BEGIN
    IF p_delete_row = 1 THEN
        DELETE FROM generated_recipes
         WHERE id = p_generated_id
           AND user_id = p_user_id;
    ELSE
        UPDATE generated_recipes
           SET recipe_list = p_updated_recipe_list
         WHERE id = p_generated_id
           AND user_id = p_user_id;
    END IF;
END $$

DELIMITER ;
