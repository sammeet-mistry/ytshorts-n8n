-- Rename existing episode titles to the new product brand.
UPDATE episodes
SET title = 'Publicnewsbrief.com'
WHERE title = 'India in 5 Stories';
