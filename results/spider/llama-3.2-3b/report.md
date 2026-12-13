# Spider dev subset: Llama 3.2 3B Instruct (Q4_K_M) on Apple M3 Pro, llama.cpp in Docker, 4 CPU threads

200 questions (50 per official hardness level), run 2026-12-13. Temperature 0.

| Stage | Metric | easy | medium | hard | extra | subset | dev-weighted (95 % CI) |
|---|---|---|---|---|---|---|---|
| first | repo | 88.0 | 78.0 | 54.0 | 34.0 | 63.5 | 69.3 (63.1-74.3) |
| first | strict | 88.0 | 76.0 | 54.0 | 32.0 | 62.5 | 68.1 (61.8-73.2) |
| first | official | 86.0 | 74.0 | 54.0 | 30.0 | 61.0 | 66.4 (60.1-71.8) |
| retry | repo | 88.0 | 84.0 | 60.0 | 38.0 | 67.5 | 73.5 (67.6-78.0) |
| retry | strict | 88.0 | 82.0 | 60.0 | 34.0 | 66.0 | 72.0 (66.0-76.7) |
| retry | official | 86.0 | 80.0 | 60.0 | 32.0 | 64.5 | 70.4 (64.1-75.2) |
| repair | repo | 88.0 | 84.0 | 60.0 | 38.0 | 67.5 | 73.5 (67.6-78.0) |
| repair | strict | 88.0 | 82.0 | 60.0 | 34.0 | 66.0 | 72.0 (66.0-76.7) |
| repair | official | 86.0 | 80.0 | 60.0 | 32.0 | 64.5 | 70.4 (64.1-75.2) |

Dev-weighted interval: Jeffreys posterior per level plus the unsampled dev questions (eval/stats.py stratified_bayes).

- Query runs: first 88.0 %, retry 95.5 %, repair 95.5 %.
- Self-correction (first -> retry) fixed 7 questions under the official match, 8 repo, 7 strict; 24 questions needed a retry. A retry only follows a database error, so it cannot break a question.
- Empty-result repair: triggered 16 times (gold also empty in 7); official 0 fixed, 0 broken, repo 0 fixed, 0 broken, strict 0 fixed, 0 broken.
- Gold query returns no rows: 12 questions (flight_2 11, world_1 1), final query passes the official match on 7; dev-weighted official accuracy without them 70.5 %.
- Latency per question: median 3.3 s, p90 11.3 s.
- Repo matcher vs official match on the final queries: repo_only: extra columns 3, repo_only: same columns (tolerance, case, order) 3.

## Failures (final stage, official metric)

**dev 96 (car_1, hard)** What is the model of the car with the smallest amount of horsepower?

```sql
-- gold
SELECT T1.Model FROM CAR_NAMES AS T1 JOIN CARS_DATA AS T2 ON T1.MakeId  =  T2.Id ORDER BY T2.horsepower ASC LIMIT 1;
-- predicted
SELECT Model
FROM car_names
WHERE MakeId = (SELECT MakeId FROM cars_data ORDER BY Horsepower LIMIT 1)
```
Returned 406 rows [['chevrolet'], ['buick'], ['plymouth']]; gold 1 rows [['amc']]

**dev 104 (car_1, hard)** What are the different models for the cards produced after 1980?

```sql
-- gold
SELECT DISTINCT T1.model FROM MODEL_LIST AS T1 JOIN CAR_NAMES AS T2 ON T1.model  =  T2.model JOIN CARS_DATA AS T3 ON T2.MakeId  =  T3.id WHERE T3.year  >  1980;
-- predicted
SELECT Model
FROM car_names
WHERE MakeId IN (
  SELECT MakeId
  FROM cars_data
  WHERE Year > 1980
)
```
Returned 406 rows [['chevrolet'], ['buick'], ['plymouth']]; gold 21 rows [['plymouth'], ['buick'], ['dodge']]

**dev 110 (car_1, medium)** What is the number of car models that are produced by each maker and what is the id and full name of each maker?

```sql
-- gold
SELECT Count(*) ,  T2.FullName ,  T2.id FROM MODEL_LIST AS T1 JOIN CAR_MAKERS AS T2 ON T1.Maker  =  T2.Id GROUP BY T2.id;
-- predicted
SELECT 
  m.Maker, 
  COUNT(m.ModelId) AS ModelCount, 
  c.Id, 
  c.FullName
FROM 
  car_makers c
  JOIN model_list m ON c.Id = m.Maker
GROUP BY 
  c.Id, c.FullName
ORDER BY 
  c.Id, c.FullName
```
Returned 22 rows [[1, 1, 1, 'American Motor Company'], [2, 2, 2, 'Volkswagen'], [3, 1, 3, 'BMW']]; gold 22 rows [[1, 'American Motor Company', 1], [2, 'Volkswagen', 2], [1, 'BMW', 3]]; passes the repo matcher

**dev 130 (car_1, extra)** What are the names of all European countries with at least 3 manufacturers?

```sql
-- gold
SELECT T1.CountryName FROM COUNTRIES AS T1 JOIN CONTINENTS AS T2 ON T1.Continent  =  T2.ContId JOIN CAR_MAKERS AS T3 ON T1.CountryId  =  T3.Country WHERE T2.Continent  =  'europe' GROUP BY T1.CountryName HAVING count(*)  >=  3;
-- predicted
SELECT c.CountryName
FROM countries c
JOIN car_makers cm ON c.CountryId = cm.Country
GROUP BY c.CountryName
HAVING COUNT(DISTINCT cm.Id) >= 3
```
Returned 4 rows [['france'], ['germany'], ['japan']]; gold 2 rows [['france'], ['germany']]

**dev 151 (car_1, extra)** Which distinctive models are produced by maker with the full name General Motors or weighing more than 3500?

```sql
-- gold
SELECT DISTINCT T2.Model FROM CAR_NAMES AS T1 JOIN MODEL_LIST AS T2 ON T1.Model  =  T2.Model JOIN CAR_MAKERS AS T3 ON T2.Maker  =  T3.Id JOIN CARS_DATA AS T4 ON T1.MakeId  =  T4.Id WHERE T3.FullName  =  'General Motors' OR T4.weight  >  3500;
-- predicted
SELECT Model
FROM car_names
JOIN cars_data ON car_names.MakeId = cars_data.Id
WHERE car_names.Make = 'General Motors' OR cars_data.Maker = 1 AND cars_data.Weight > 3500
```
Error: no such column: cars_data.Maker

**dev 157 (car_1, extra)** For model volvo, how many cylinders does the car with the least accelerate have?

```sql
-- gold
SELECT T1.cylinders FROM CARS_DATA AS T1 JOIN CAR_NAMES AS T2 ON T1.Id  =  T2.MakeId WHERE T2.Model  =  'volvo' ORDER BY T1.accelerate ASC LIMIT 1;
-- predicted
SELECT CarsData.Cylinders 
FROM model_list 
JOIN cars_data ON model_list.Model = cars_data.Model 
WHERE model_list.Model = 'volvo' 
ORDER BY CarsData.Accelerate ASC LIMIT 1
```
Error: no such column: CarsData.Cylinders

**dev 167 (car_1, extra)** Among the cars with more than lowest horsepower, which ones do not have more than 3 cylinders? List the car makeid and make name.

```sql
-- gold
SELECT T2.MakeId ,  T2.Make FROM CARS_DATA AS T1 JOIN CAR_NAMES AS T2 ON T1.Id  =  T2.MakeId WHERE T1.Horsepower  >  (SELECT min(Horsepower) FROM CARS_DATA) AND T1.Cylinders  <=  3;
-- predicted
SELECT MakeId, Make
FROM car_names
WHERE Horsepower > (SELECT MIN(Horsepower) FROM cars_data)
AND Cylinders <= 3
```
Error: no such column: Horsepower

**dev 172 (car_1, extra)** What are the different models wthat are lighter than 3500 but were not built by the Ford Motor Company?

```sql
-- gold
SELECT DISTINCT T1.model FROM MODEL_LIST AS T1 JOIN CAR_NAMES AS T2 ON T1.Model  =  T2.Model JOIN CARS_DATA AS T3 ON T2.MakeId  =  T3.Id JOIN CAR_MAKERS AS T4 ON T1.Maker  =  T4.Id WHERE T3.weight  <  3500 AND T4.FullName != 'Ford Motor Company';
-- predicted
SELECT Model
FROM car_names
JOIN cars_data ON car_names.MakeId = cars_data.Id
WHERE cars_data.Weight < 3500 AND car_names.Make != 4
```
Returned 293 rows [['plymouth'], ['amc'], ['ford']]; gold 26 rows [['plymouth'], ['amc'], ['citroen']]

**dev 175 (car_1, extra)** Which are the car makers which produce at least 2 models and more than 3 car makers ? List the id and the maker .

```sql
-- gold
select t1.id ,  t1.maker from car_makers as t1 join model_list as t2 on t1.id  =  t2.maker group by t1.id having count(*)  >=  2 intersect select t1.id ,  t1.maker from car_makers as t1 join model_list as t2 on t1.id  =  t2.maker join car_names as t3 on t2.model  =  t3.model group by t1.id having count(*)  >  3;
-- predicted
SELECT Id, Maker
FROM car_makers
WHERE Id IN (
  SELECT Maker
  FROM model_list
  GROUP BY Maker
  HAVING COUNT(Model) > 1
)
AND Id NOT IN (
  SELECT Maker
  FROM car_makers
  GROUP BY Maker
  HAVING COUNT(Id) > 3
)
```
Returned 7 rows [[2, 'volkswagen'], [4, 'gm'], [5, 'ford']]; gold 6 rows [[2, 'volkswagen'], [4, 'gm'], [5, 'ford']]

**dev 176 (car_1, extra)** What are the ids and makers of all car makers that produce at least 2 models and make more than 3 cars?

```sql
-- gold
SELECT T1.Id ,  T1.Maker FROM CAR_MAKERS AS T1 JOIN MODEL_LIST AS T2 ON T1.Id  =  T2.Maker GROUP BY T1.Id HAVING count(*)  >=  2 INTERSECT SELECT T1.Id ,  T1.Maker FROM CAR_MAKERS AS T1 JOIN MODEL_LIST AS T2 ON T1.Id  =  T2.Maker JOIN CAR_NAMES AS T3 ON T2.model  =  T3.model GROUP BY T1.Id HAVING count(*)  >  3;
-- predicted
SELECT Id, Maker
FROM car_makers
WHERE Id IN (
  SELECT Maker
  FROM model_list
  GROUP BY Maker
  HAVING COUNT(Model) >= 2
)
AND Id IN (
  SELECT Id
  FROM car_makers
  GROUP BY Id
  HAVING COUNT(DISTINCT Country) > 3
)
```
Returned 0 rows []; gold 6 rows [[2, 'volkswagen'], [4, 'gm'], [5, 'ford']]

**dev 38 (concert_singer, hard)** What are the names of the singers who performed in a concert in 2014?

```sql
-- gold
SELECT T2.name FROM singer_in_concert AS T1 JOIN singer AS T2 ON T1.singer_id  =  T2.singer_id JOIN concert AS T3 ON T1.concert_id  =  T3.concert_id WHERE T3.year  =  2014
-- predicted
SELECT T2.Name
FROM concert AS T1
JOIN singer_in_concert AS T2 ON T1.concert_ID = T2.concert_ID
WHERE T1.Year = '2014'
```
Error: no such column: T2.Name

**dev 399 (course_teach, medium)** Show names of teachers and the courses they are arranged to teach.

```sql
-- gold
SELECT T3.Name ,  T2.Course FROM course_arrange AS T1 JOIN course AS T2 ON T1.Course_ID  =  T2.Course_ID JOIN teacher AS T3 ON T1.Teacher_ID  =  T3.Teacher_ID
-- predicted
SELECT T1.Name, T2.Course
FROM teacher T1
JOIN course_arrange T2 ON T1.Teacher_ID = T2.Teacher_ID
```
Error: no such column: T2.Course

**dev 401 (course_teach, hard)** Show names of teachers and the courses they are arranged to teach in ascending alphabetical order of the teacher's name.

```sql
-- gold
SELECT T3.Name ,  T2.Course FROM course_arrange AS T1 JOIN course AS T2 ON T1.Course_ID  =  T2.Course_ID JOIN teacher AS T3 ON T1.Teacher_ID  =  T3.Teacher_ID ORDER BY T3.Name
-- predicted
SELECT T1.Name, T2.Course
FROM teacher AS T1
JOIN course_arrange AS T2 ON T1.Teacher_ID = T2.Teacher_ID
ORDER BY T1.Name ASC
```
Error: no such column: T2.Course

**dev 312 (cre_Doc_Template_Mgt, extra)** Return the id and type code of the template that is used for the greatest number of documents.

```sql
-- gold
SELECT T1.template_id ,  T2.Template_Type_Code FROM Documents AS T1 JOIN Templates AS T2 ON T1.template_id  =  T2.template_id GROUP BY T1.template_id ORDER BY count(*) DESC LIMIT 1
-- predicted
SELECT T.Template_ID, RT.Template_Type_Code
FROM Templates T
JOIN Documents D ON T.Template_ID = D.Template_ID
JOIN Ref_Template_Types RT ON T.Template_Type_Code = RT.Template_Type_Code
GROUP BY T.Template_ID, RT.Template_Type_Code
ORDER BY COUNT(D.Document_ID) DESC
LIMIT 1
```
Returned 1 rows [[11, 'BK']]; gold 1 rows [[25, 'PP']]

**dev 343 (cre_Doc_Template_Mgt, extra)** Which template type code is used by most number of documents?

```sql
-- gold
SELECT T1.template_type_code FROM Templates AS T1 JOIN Documents AS T2 ON T1.template_id  =  T2.template_id GROUP BY T1.template_type_code ORDER BY count(*) DESC LIMIT 1
-- predicted
SELECT T1.Template_Type_Code, COUNT(DISTINCT T2.Document_ID) AS Document_Count
FROM Ref_Template_Types T1
JOIN Documents T2 ON T1.Template_Type_Code = T2.Template_ID
GROUP BY T1.Template_Type_Code
ORDER BY Document_Count DESC
LIMIT 1
```
Returned 0 rows []; gold 1 rows [['BK']]

**dev 374 (cre_Doc_Template_Mgt, extra)** Return the id and name of the document with the most paragraphs.

```sql
-- gold
SELECT T1.document_id ,  T2.document_name FROM Paragraphs AS T1 JOIN Documents AS T2 ON T1.document_id  =  T2.document_id GROUP BY T1.document_id ORDER BY count(*) DESC LIMIT 1
-- predicted
SELECT D.Document_ID, D.Document_Name
FROM Documents D
WHERE D.Document_ID = (SELECT Template_ID
                      FROM Documents
                      GROUP BY Template_ID
                      ORDER BY COUNT(Documents.Document_ID) DESC
                      LIMIT 1)
```
Returned 0 rows []; gold 1 rows [[2394, 'Customer reviews']]

**dev 921 (dog_kennels, hard)** Find the average age of the dogs who went through treatments.

```sql
-- gold
SELECT avg(age) FROM Dogs WHERE dog_id IN ( SELECT dog_id FROM Treatments )
-- predicted
SELECT AVG(T1.age) 
FROM Dogs AS T1 
JOIN Treatments AS T2 ON T1.dog_id = T2.dog_id 
WHERE T2.date_of_treatment IS NOT NULL
```
Returned 1 rows [[5.47]]; gold 1 rows [[5.11]]

**dev 935 (dog_kennels, extra)** Which breed do the most dogs have? Give me the breed name.

```sql
-- gold
SELECT T1.breed_name FROM Breeds AS T1 JOIN Dogs AS T2 ON T1.breed_code  =  T2.breed_code GROUP BY T1.breed_name ORDER BY count(*) DESC LIMIT 1
-- predicted
SELECT breed_name 
FROM Breeds 
GROUP BY breed_name 
ORDER BY COUNT(breed_code) DESC 
LIMIT 1
```
Returned 1 rows [['Husky']]; gold 1 rows [['Bulldog']]

**dev 945 (dog_kennels, extra)** Which professionals have operated a treatment that costs less than the average? Give me theor first names and last names.

```sql
-- gold
SELECT DISTINCT T1.first_name ,  T1.last_name FROM Professionals AS T1 JOIN Treatments AS T2 WHERE cost_of_treatment  <  ( SELECT avg(cost_of_treatment) FROM Treatments )
-- predicted
SELECT T1.first_name, T1.last_name
FROM Professionals AS T1
JOIN Treatments AS T2 ON T1.professional_id = T2.professional_id
WHERE T2.cost_of_treatment < (SELECT AVG(cost_of_treatment) FROM Treatments)
```
Returned 8 rows [['Domenica', 'Jacobs'], ['Vernice', 'Tillman'], ['Karley', 'Hyatt']]; gold 15 rows [['Taryn', 'Braun'], ['Jayson', 'Ullrich'], ['Olaf', 'Watsica']]

**dev 960 (dog_kennels, extra)** List the last name of the owner owning the youngest dog.

```sql
-- gold
SELECT T1.last_name FROM Owners AS T1 JOIN Dogs AS T2 ON T1.owner_id  =  T2.owner_id WHERE T2.age  =  ( SELECT max(age) FROM Dogs )
-- predicted
SELECT T1.last_name
FROM Owners AS T1
JOIN Dogs AS T2 ON T1.owner_id = T2.owner_id
WHERE T2.age = (SELECT MIN(age) FROM Dogs)
```
Returned 1 rows [['Nicolas']]; gold 3 rows [['Feil'], ['Fisher'], ['Rippin']]

**dev 989 (dog_kennels, easy)** Tell me the age of the oldest dog.

```sql
-- gold
SELECT max(age) FROM Dogs
-- predicted
SELECT T1.age
FROM Dogs AS T1
JOIN Owners AS T2 ON T1.owner_id = T2.owner_id
ORDER BY T1.date_of_birth DESC
LIMIT 1
```
Returned 1 rows [['4']]; gold 1 rows [['9']]

**dev 288 (employee_hire_evaluation, medium)** For each shop, return the number of employees working there and the name of the shop.

```sql
-- gold
SELECT count(*) ,  t2.name FROM hiring AS t1 JOIN shop AS t2 ON t1.shop_id  =  t2.shop_id GROUP BY t2.name
-- predicted
SELECT 
  shop.Name, 
  COUNT(hiring.Shop_ID) AS Number_of_employees
FROM 
  shop
  LEFT JOIN hiring ON shop.Shop_ID = hiring.Shop_ID
GROUP BY 
  shop.Name
```
Returned 9 rows [['FC Haka', 2], ['FC Honka', 0], ['FC Inter', 1]]; gold 6 rows [[2, 'FC Haka'], [1, 'FC Inter'], [1, 'FC KooTeePee']]

**dev 197 (flight_2, medium)** Which city and country is the Alton airport at?

```sql
-- gold
SELECT City ,  Country FROM AIRPORTS WHERE AirportName  =  "Alton"
-- predicted
SELECT City, Country 
FROM airports 
WHERE AirportCode = 'ALN'
```
Returned 1 rows [['Alton ', 'United States ']]; gold 0 rows []

**dev 221 (flight_2, extra)** Which city has most number of arriving flights?

```sql
-- gold
SELECT T1.City FROM AIRPORTS AS T1 JOIN FLIGHTS AS T2 ON T1.AirportCode  =  T2.DestAirport GROUP BY T1.City ORDER BY count(*) DESC LIMIT 1
-- predicted
SELECT SourceAirport, COUNT(*) as num_flights
FROM flights
GROUP BY SourceAirport
ORDER BY num_flights DESC
LIMIT 1
```
Returned 1 rows [[' AXG', 20]]; gold 0 rows []

**dev 222 (flight_2, extra)** Which city has the most frequent destination airport?

```sql
-- gold
SELECT T1.City FROM AIRPORTS AS T1 JOIN FLIGHTS AS T2 ON T1.AirportCode  =  T2.DestAirport GROUP BY T1.City ORDER BY count(*) DESC LIMIT 1
-- predicted
SELECT SourceAirport
FROM flights
GROUP BY SourceAirport
ORDER BY COUNT(Distinct DestAirport) DESC
LIMIT 1
```
Returned 1 rows [[' AXG']]; gold 0 rows []

**dev 228 (flight_2, extra)** Give the code of the airport with the least flights.

```sql
-- gold
SELECT T1.AirportCode FROM AIRPORTS AS T1 JOIN FLIGHTS AS T2 ON T1.AirportCode  =  T2.DestAirport OR T1.AirportCode  =  T2.SourceAirport GROUP BY T1.AirportCode ORDER BY count(*) LIMIT 1
-- predicted
SELECT SourceAirport
FROM flights
GROUP BY SourceAirport
ORDER BY COUNT(Distinct FlightNo) ASC
LIMIT 1
```
Returned 1 rows [[' AID']]; gold 0 rows []

**dev 229 (flight_2, extra)** Which airline has most number of flights?

```sql
-- gold
SELECT T1.Airline FROM AIRLINES AS T1 JOIN FLIGHTS AS T2 ON T1.uid  =  T2.Airline GROUP BY T1.Airline ORDER BY count(*) DESC LIMIT 1
-- predicted
SELECT Airline, COUNT(*) as num_flights
FROM flights
GROUP BY Airline
ORDER BY num_flights DESC
LIMIT 1
```
Returned 1 rows [[1, 100]]; gold 1 rows [['Virgin America']]

**dev 231 (flight_2, extra)** Find the abbreviation and country of the airline that has fewest number of flights?

```sql
-- gold
SELECT T1.Abbreviation ,  T1.Country FROM AIRLINES AS T1 JOIN FLIGHTS AS T2 ON T1.uid  =  T2.Airline GROUP BY T1.Airline ORDER BY count(*) LIMIT 1
-- predicted
SELECT Abbreviation, Country
FROM airlines
WHERE uid = (SELECT Airline
             FROM flights
             GROUP BY Airline
             ORDER BY COUNT(Distinct FlightNo) ASC
             LIMIT 1)
```
Returned 1 rows [['UAL', 'USA']]; gold 1 rows [['AirTran', 'USA']]

**dev 258 (flight_2, hard)** Which airports do not have departing or arriving flights?

```sql
-- gold
SELECT AirportName FROM Airports WHERE AirportCode NOT IN (SELECT SourceAirport FROM Flights UNION SELECT DestAirport FROM Flights)
-- predicted
SELECT City 
FROM airports 
WHERE AirportCode NOT IN (SELECT DestAirport FROM flights) 
AND AirportCode NOT IN (SELECT SourceAirport FROM flights)
```
Returned 100 rows [['Aberdeen '], ['Aberdeen '], ['Abilene ']]; gold 100 rows [['Phillips AAF '], ['Municipal '], ['Dyess AFB ']]

**dev 873 (network_1, easy)** What is Kyle's id?

```sql
-- gold
SELECT ID FROM Highschooler WHERE name  =  "Kyle"
-- predicted
SELECT liked_id FROM Likes WHERE student_id = 1689
```
Returned 1 rows [[1709]]; gold 1 rows [[1934]]

**dev 886 (network_1, extra)** What is the name of the high schooler who has the greatest number of friends?

```sql
-- gold
SELECT T2.name FROM Friend AS T1 JOIN Highschooler AS T2 ON T1.student_id  =  T2.id GROUP BY T1.student_id ORDER BY count(*) DESC LIMIT 1
-- predicted
SELECT name
FROM Highschooler
WHERE ID IN (
  SELECT friend_id
  FROM Friend
  GROUP BY friend_id
  ORDER BY COUNT(*) DESC
  LIMIT 1
)
```
Returned 1 rows [['Kyle']]; gold 1 rows [['Andrew']]

**dev 896 (network_1, hard)** Show names of all high school students who do not have any friends.

```sql
-- gold
SELECT name FROM Highschooler EXCEPT SELECT T2.name FROM Friend AS T1 JOIN Highschooler AS T2 ON T1.student_id  =  T2.id
-- predicted
SELECT name
FROM Highschooler
WHERE ID NOT IN (SELECT friend_id FROM Friend)
```
Returned 1 rows [['Jordan']]; gold 2 rows [['Brittany'], ['John']]

**dev 897 (network_1, hard)** What are the names of students who have no friends?

```sql
-- gold
SELECT name FROM Highschooler EXCEPT SELECT T2.name FROM Friend AS T1 JOIN Highschooler AS T2 ON T1.student_id  =  T2.id
-- predicted
SELECT name
FROM Highschooler
WHERE ID NOT IN (SELECT friend_id FROM Friend)
```
Returned 1 rows [['Jordan']]; gold 2 rows [['Brittany'], ['John']]

**dev 907 (network_1, extra)** Give the name of the student with the most likes.

```sql
-- gold
SELECT T2.name FROM Likes AS T1 JOIN Highschooler AS T2 ON T1.student_id  =  T2.id GROUP BY T1.student_id ORDER BY count(*) DESC LIMIT 1
-- predicted
SELECT name
FROM Highschooler
WHERE ID = (SELECT liked_id FROM Likes GROUP BY liked_id ORDER BY COUNT(*) DESC LIMIT 1)
```
Returned 1 rows [['Cassandra']]; gold 1 rows [['John']]

**dev 914 (network_1, hard)** Find the average grade of all students who have some friends.

```sql
-- gold
SELECT avg(grade) FROM Highschooler WHERE id IN (SELECT T1.student_id FROM Friend AS T1 JOIN Highschooler AS T2 ON T1.student_id  =  T2.id)
-- predicted
SELECT AVG(grade) 
FROM Highschooler 
WHERE ID IN (SELECT friend_id FROM Friend)
```
Returned 1 rows [[10.6]]; gold 1 rows [[10.43]]

**dev 832 (orchestra, medium)** What are the maximum and minimum share of performances whose type is not "Live final".

```sql
-- gold
SELECT max(SHARE) ,  min(SHARE) FROM performance WHERE TYPE != "Live final"
-- predicted
SELECT 
  MAX(CAST(SUBSTR(Share, 1, INSTR(Share, '%')) AS REAL)) AS max_share,
  MIN(CAST(SUBSTR(Share, 1, INSTR(Share, '%')) AS REAL)) AS min_share
FROM 
  performance
WHERE 
  Type != 'Live final'
```
Returned 1 rows [[44.7, 22.7]]; gold 1 rows [['44.7%', '22.7%']]

**dev 856 (orchestra, hard)** Show the record companies shared by orchestras founded before 2003 and after 2003.

```sql
-- gold
SELECT Record_Company FROM orchestra WHERE Year_of_Founded  <  2003 INTERSECT SELECT Record_Company FROM orchestra WHERE Year_of_Founded  >  2003
-- predicted
SELECT 
  Record_Company
FROM 
  orchestra
WHERE 
  Year_of_Founded < 2003
OR 
  Year_of_Founded > 2003
```
Returned 10 rows [['Columbia Masterworks'], ['Philips'], ['Kultur']]; gold 1 rows [['Decca Records']]

**dev 57 (pets_1, extra)** Find the first name of students who have cat or dog pet.

```sql
-- gold
SELECT DISTINCT T1.Fname FROM student AS T1 JOIN has_pet AS T2 ON T1.stuid  =  T2.stuid JOIN pets AS T3 ON T3.petid  =  T2.petid WHERE T3.pettype  =  'cat' OR T3.pettype  =  'dog'
-- predicted
SELECT Fname
FROM Student
WHERE StuID IN (SELECT StuID FROM Has_Pet WHERE PetID IN (SELECT PetID FROM Pets WHERE PetType IN ('cat', 'dog')))
```
Returned 2 rows [['Linda'], ['Tracy']]; gold 2 rows [['Linda'], ['Tracy']]; passes the repo matcher

**dev 66 (pets_1, extra)** What is the first name of every student who has a dog but does not have a cat?

```sql
-- gold
SELECT T1.fname ,  T1.age FROM student AS T1 JOIN has_pet AS T2 ON T1.stuid  =  T2.stuid JOIN pets AS T3 ON T3.petid  =  T2.petid WHERE T3.pettype  =  'dog' AND T1.stuid NOT IN (SELECT T1.stuid FROM student AS T1 JOIN has_pet AS T2 ON T1.stuid  =  T2.stuid JOIN pets AS T3 ON T3.petid  =  T2.petid WHERE T3.pettype  =  'cat')
-- predicted
SELECT Fname
FROM Student
WHERE StuID IN (SELECT StuID FROM Has_Pet WHERE PetID IN (SELECT PetID FROM Pets WHERE PetType = 'dog'))
AND StuID NOT IN (SELECT StuID FROM Has_Pet WHERE PetID IN (SELECT PetID FROM Pets WHERE PetType = 'cat'))
```
Returned 1 rows [['Tracy']]; gold 2 rows [['Tracy', 19], ['Tracy', 19]]

**dev 1020 (singer, medium)** Show distinct names of singers that have songs with sales more than 300000.

```sql
-- gold
SELECT DISTINCT T1.Name FROM singer AS T1 JOIN song AS T2 ON T1.Singer_ID  =  T2.Singer_ID WHERE T2.Sales  >  300000
-- predicted
SELECT DISTINCT Name
FROM singer
WHERE Singer_ID IN (
  SELECT Singer_ID
  FROM song
  WHERE Sales > 300000
)
```
Returned 3 rows [['Liliane Bettencourt'], ['Christy Walton'], ['Iris Fontbona']]; gold 3 rows [['Liliane Bettencourt'], ['Christy Walton'], ['Iris Fontbona']]; passes the repo matcher

**dev 1029 (singer, hard)** What are the citizenships that are shared by singers with a birth year before 1945 and after 1955?

```sql
-- gold
SELECT Citizenship FROM singer WHERE Birth_Year  <  1945 INTERSECT SELECT Citizenship FROM singer WHERE Birth_Year  >  1955
-- predicted
SELECT DISTINCT Citizenship
FROM singer
WHERE Birth_Year < 1945 AND Birth_Year > 1955
```
Returned 0 rows []; gold 1 rows [['United States']]

**dev 515 (student_transcripts_tracking, extra)** Which department offers the most number of degrees? List department name and id.

```sql
-- gold
SELECT T2.department_name ,  T1.department_id FROM Degree_Programs AS T1 JOIN Departments AS T2 ON T1.department_id  =  T2.department_id GROUP BY T1.department_id ORDER BY count(*) DESC LIMIT 1
-- predicted
SELECT D.department_name, D.department_id
FROM Degree_Programs D
GROUP BY D.department_id
ORDER BY COUNT(D.degree_program_id) DESC
LIMIT 1
```
Error: no such column: D.department_name

**dev 525 (student_transcripts_tracking, medium)** What are the names and id of courses having at most 2 sections?

```sql
-- gold
SELECT T1.course_name ,  T1.course_id FROM Courses AS T1 JOIN Sections AS T2 ON T1.course_id  =  T2.course_id GROUP BY T1.course_id HAVING count(*)  <=  2
-- predicted
SELECT 
  C.course_id, 
  C.course_name
FROM 
  Courses C
WHERE 
  (SELECT COUNT(*) FROM Sections S WHERE S.course_id = C.course_id) <= 2
```
Returned 15 rows [[1, 'ds'], [2, 'math'], [3, 'os']]; gold 11 rows [['ds', 1], ['math', 2], ['en', 4]]

**dev 537 (student_transcripts_tracking, extra)** Find the kind of program which most number of students are enrolled in?

```sql
-- gold
SELECT T1.degree_summary_name FROM Degree_Programs AS T1 JOIN Student_Enrolment AS T2 ON T1.degree_program_id  =  T2.degree_program_id GROUP BY T1.degree_summary_name ORDER BY count(*) DESC LIMIT 1
-- predicted
SELECT 
  dp.degree_summary_name, 
  COUNT(se.student_enrolment_id) AS num_students
FROM 
  Degree_Programs dp
  JOIN Student_Enrolment se ON dp.degree_program_id = se.degree_program_id
GROUP BY 
  dp.degree_summary_name
ORDER BY 
  num_students DESC
LIMIT 1
```
Returned 1 rows [['Bachelor', 8]]; gold 1 rows [['Bachelor']]; passes the repo matcher

**dev 549 (student_transcripts_tracking, extra)** Find the last name of the students who currently live in the state of North Carolina but have not registered in any degree program.

```sql
-- gold
SELECT T1.last_name FROM Students AS T1 JOIN Addresses AS T2 ON T1.current_address_id  =  T2.address_id WHERE T2.state_province_county  =  'NorthCarolina' EXCEPT SELECT DISTINCT T3.last_name FROM Students AS T3 JOIN Student_Enrolment AS T4 ON T3.student_id  =  T4.student_id
-- predicted
SELECT T1.last_name
FROM Students AS T1
JOIN Addresses AS T2 ON T1.current_address_id = T2.address_id
WHERE T2.state_province_county = 'North Carolina' AND T1.date_left IS NULL
```
Returned 0 rows []; gold 2 rows [['Gleichner'], ['Weimann']]

**dev 561 (student_transcripts_tracking, extra)** Which address holds the most number of students currently? List the address id and all lines.

```sql
-- gold
SELECT T1.address_id ,  T1.line_1 ,  T1.line_2 FROM Addresses AS T1 JOIN Students AS T2 ON T1.address_id  =  T2.current_address_id GROUP BY T1.address_id ORDER BY count(*) DESC LIMIT 1
-- predicted
SELECT address_id, line_1, line_2, line_3, city, zip_postcode, state_province_county, country, other_address_details
FROM Addresses
WHERE address_id IN (
  SELECT current_address_id
  FROM Students
  GROUP BY current_address_id
  ORDER BY COUNT(current_address_id) DESC
  LIMIT 1
)
```
Returned 1 rows [[9, '0643 Muller Vista', 'Suite 383', None, 'Port Elvisfurt', '777', 'NorthCarolina', 'Gabon', None]]; gold 1 rows [[9, '0643 Muller Vista', 'Suite 383']]; passes the repo matcher

**dev 571 (student_transcripts_tracking, hard)** How many times at most can a course enrollment result show in different transcripts? Also show the course enrollment id.

```sql
-- gold
SELECT count(*) ,  student_course_id FROM Transcript_Contents GROUP BY student_course_id ORDER BY count(*) DESC LIMIT 1
-- predicted
SELECT COUNT(DISTINCT T2.student_course_id) AS max_enrollments,
       T2.student_course_id
FROM Student_Enrolment_Courses T2
JOIN Student_Enrolment T1 ON T2.student_enrolment_id = T1.student_enrolment_id
GROUP BY T2.student_course_id
```
Returned 15 rows [[1, 0], [1, 1], [1, 2]]; gold 1 rows [[4, 0]]

**dev 572 (student_transcripts_tracking, hard)** What is the maximum number of times that a course shows up in different transcripts and what is that course's enrollment id?

```sql
-- gold
SELECT count(*) ,  student_course_id FROM Transcript_Contents GROUP BY student_course_id ORDER BY count(*) DESC LIMIT 1
-- predicted
SELECT 
  COUNT(DISTINCT T2.student_course_id) AS max_transcript_count,
  T1.course_id
FROM 
  Courses AS T1
  JOIN Student_Enrolment_Courses AS T2 ON T1.course_id = T2.course_id
GROUP BY 
  T1.course_id
ORDER BY 
  max_transcript_count DESC
LIMIT 1
```
Returned 1 rows [[2, 14]]; gold 1 rows [[4, 0]]

**dev 576 (student_transcripts_tracking, extra)** What is the id of the semester that had both Masters and Bachelors students enrolled?

```sql
-- gold
SELECT DISTINCT T2.semester_id FROM Degree_Programs AS T1 JOIN Student_Enrolment AS T2 ON T1.degree_program_id  =  T2.degree_program_id WHERE degree_summary_name  =  'Master' INTERSECT SELECT DISTINCT T2.semester_id FROM Degree_Programs AS T1 JOIN Student_Enrolment AS T2 ON T1.degree_program_id  =  T2.degree_program_id WHERE degree_summary_name  =  'Bachelor'
-- predicted
SELECT semester_id 
FROM Student_Enrolment 
WHERE degree_program_id IN (SELECT degree_program_id FROM Degree_Programs WHERE degree_summary_name = 'Master') 
OR degree_program_id IN (SELECT degree_program_id FROM Degree_Programs WHERE degree_summary_name = 'Bachelors')
```
Returned 7 rows [[13], [1], [13]]; gold 1 rows [[13]]

**dev 581 (student_transcripts_tracking, easy)** Describe the section h.

```sql
-- gold
SELECT section_description FROM Sections WHERE section_name  =  'h'
-- predicted
SELECT T1.section_name
FROM Sections AS T1
JOIN Courses AS T2 ON T1.course_id = T2.course_id
WHERE T1.section_id = 3
```
Returned 1 rows [['c']]; gold 1 rows [['et']]

**dev 613 (tvshow, easy)** List the Episode of all TV series sorted by rating.

```sql
-- gold
SELECT Episode FROM TV_series ORDER BY rating
-- predicted
SELECT Episode 
FROM TV_series 
ORDER BY Rating DESC
```
Returned 12 rows [['A Love of a Lifetime'], ['Friendly Skies'], ['Game Three']]; gold 12 rows [['The Hanged Man'], ['Double Down'], ['Home By Another Way']]; passes the repo matcher

**dev 616 (tvshow, medium)** What are 3 most highly rated episodes in the TV series table and what were those ratings?

```sql
-- gold
SELECT Episode ,  Rating FROM TV_series ORDER BY Rating DESC LIMIT 3;
-- predicted
SELECT Rating, Share, 18_49_Rating_Share 
FROM TV_series 
ORDER BY Rating DESC LIMIT 3
```
Error: unrecognized token: "18_49_Rating_Share"

**dev 636 (tvshow, hard)** What are the countries that are not playing cartoons written by Todd Casey?

```sql
-- gold
SELECT country FROM TV_Channel EXCEPT SELECT T1.country FROM TV_Channel AS T1 JOIN cartoon AS T2 ON T1.id = T2.Channel WHERE T2.written_by  =  'Todd Casey'
-- predicted
SELECT DISTINCT T1.Country
FROM TV_Channel AS T1
JOIN Cartoon AS T2 ON T1.id = T2.Channel
WHERE T2.Written_by = 'Todd Casey' AND T1.Content != 'cartoon'
```
Returned 2 rows [['United Kingdom'], ['Italy']]; gold 1 rows [['Poland']]

**dev 724 (world_1, medium)** What is the average life expectancy in African countries that are republics?

```sql
-- gold
SELECT avg(LifeExpectancy) FROM country WHERE Continent  =  "Africa" AND GovernmentForm  =  "Republic"
-- predicted
SELECT AVG(LifeExpectancy) AS AverageLifeExpectancy
FROM country
WHERE Region = 'Central Africa' AND GovernmentForm = 'Republic'
AND Continent = 'Africa'
```
Returned 1 rows [[50.31]]; gold 1 rows [[50.84]]

**dev 728 (world_1, easy)** How many people live in Gelderland district?

```sql
-- gold
SELECT sum(Population) FROM city WHERE District  =  "Gelderland"
-- predicted
SELECT Population
FROM city
WHERE District = 'Gelderland'
```
Returned 4 rows [[153491], [152463], [138020]]; gold 1 rows [[545548]]

**dev 744 (world_1, easy)** How many countries speak both English and Dutch?

```sql
-- gold
SELECT COUNT(*) FROM (SELECT T1.Name FROM country AS T1 JOIN countrylanguage AS T2 ON T1.Code  =  T2.CountryCode WHERE T2.Language  =  "English" INTERSECT SELECT T1.Name FROM country AS T1 JOIN countrylanguage AS T2 ON T1.Code  =  T2.CountryCode WHERE T2.Language  =  "Dutch")
-- predicted
SELECT COUNT(DISTINCT CountryCode) 
FROM countrylanguage 
WHERE Language = 'English' AND Language = 'Dutch'
```
Returned 1 rows [[0]]; gold 1 rows [[3]]

**dev 747 (world_1, extra)** Give the names of nations that speak both English and French.

```sql
-- gold
SELECT T1.Name FROM country AS T1 JOIN countrylanguage AS T2 ON T1.Code  =  T2.CountryCode WHERE T2.Language  =  "English" INTERSECT SELECT T1.Name FROM country AS T1 JOIN countrylanguage AS T2 ON T1.Code  =  T2.CountryCode WHERE T2.Language  =  "French"
-- predicted
SELECT T1.Name 
FROM country AS T1 
JOIN countrylanguage AS T2 ON T1.Code = T2.CountryCode 
WHERE T2.Language = 'English' AND T2.Language = 'French'
```
Returned 0 rows []; gold 6 rows [['Canada'], ['Monaco'], ['Seychelles']]

**dev 754 (world_1, extra)** What are the countries where either English or Dutch is the official language ?

```sql
-- gold
select t1.name from country as t1 join countrylanguage as t2 on t1.code  =  t2.countrycode where t2.language  =  "english" and isofficial  =  "t" union select t1.name from country as t1 join countrylanguage as t2 on t1.code  =  t2.countrycode where t2.language  =  "dutch" and isofficial  =  "t"
-- predicted
SELECT country.Name
FROM country
JOIN countrylanguage ON country.Code = countrylanguage.CountryCode
WHERE countrylanguage.Language IN ('English', 'Dutch') AND countrylanguage.IsOfficial = 'T'
```
Returned 48 rows [['Aruba'], ['Anguilla'], ['Netherlands Antilles']]; gold 0 rows []

**dev 756 (world_1, extra)** Which language is the most popular on the Asian continent?

```sql
-- gold
SELECT T2.Language FROM country AS T1 JOIN countrylanguage AS T2 ON T1.Code  =  T2.CountryCode WHERE T1.Continent  =  "Asia" GROUP BY T2.Language ORDER BY COUNT (*) DESC LIMIT 1
-- predicted
SELECT Language
FROM countrylanguage
WHERE CountryCode IN (SELECT Code FROM country WHERE Continent = 'Asia')
ORDER BY Percentage DESC
LIMIT 1
```
Returned 1 rows [['Dhivehi']]; gold 1 rows [['Arabic']]

**dev 765 (world_1, extra)** Give the mean life expectancy of countries in which English is not the official language.

```sql
-- gold
SELECT avg(LifeExpectancy) FROM country WHERE Name NOT IN (SELECT T1.Name FROM country AS T1 JOIN countrylanguage AS T2 ON T1.Code  =  T2.CountryCode WHERE T2.Language  =  "English" AND T2.IsOfficial  =  "T")
-- predicted
SELECT AVG(LifeExpectancy) AS mean_life_expectancy
FROM country
WHERE Language IN (SELECT Language FROM countrylanguage WHERE IsOfficial = 'F')
```
Error: no such column: Language

**dev 773 (world_1, hard)** Which countries have greater area than that of any country in Europe?

```sql
-- gold
SELECT Name FROM country WHERE SurfaceArea  >  (SELECT min(SurfaceArea) FROM country WHERE Continent  =  "Europe")
-- predicted
SELECT c.Name, c.SurfaceArea
FROM country c
WHERE c.SurfaceArea > (SELECT MAX(SurfaceArea) FROM country WHERE Continent = 'Europe' AND SurfaceArea IS NOT NULL)
```
Returned 0 rows []; gold 238 rows [['Aruba'], ['Afghanistan'], ['Angola']]

**dev 777 (world_1, extra)** What are the Asian countries which have a population larger than that of any country in Africa?

```sql
-- gold
SELECT Name FROM country WHERE Continent  =  "Asia"  AND population  >  (SELECT min(population) FROM country WHERE Continent  =  "Africa")
-- predicted
SELECT Name
FROM country
WHERE Code IN (
  SELECT Code
  FROM country
  WHERE Continent = 'Asia'
  GROUP BY Code
  HAVING SUM(Population) > (
    SELECT MAX(Population)
    FROM country
    WHERE Continent = 'Africa'
  )
)
```
Returned 6 rows [['Bangladesh'], ['China'], ['Indonesia']]; gold 51 rows [['Afghanistan'], ['United Arab Emirates'], ['Armenia']]

**dev 785 (world_1, extra)** What are the names of cities in Europe for which English is not the official language?

```sql
-- gold
SELECT DISTINCT T2.Name FROM country AS T1 JOIN city AS T2 ON T2.CountryCode  =  T1.Code WHERE T1.Continent  =  'Europe' AND T1.Name NOT IN (SELECT T3.Name FROM country AS T3 JOIN countrylanguage AS T4 ON T3.Code  =  T4.CountryCode WHERE T4.IsOfficial  =  'T' AND T4.Language  =  'English')
-- predicted
SELECT DISTINCT c.Name
FROM city c
JOIN countrylanguage cl ON c.CountryCode = cl.CountryCode
WHERE c.District NOT LIKE '%Europe%' AND cl.IsOfficial = 'F'
```
Returned 3895 rows [['Oranjestad'], ['Kabul'], ['Qandahar']]; gold 753 rows [['Amsterdam'], ['Rotterdam'], ['Haag']]

**dev 794 (world_1, extra)** Find the number of cities in each district whose population is greater than the average population of cities?

```sql
-- gold
SELECT count(*) ,  District FROM city WHERE Population  >  (SELECT avg(Population) FROM city) GROUP BY District
-- predicted
SELECT 
  District, 
  COUNT(CASE WHEN Population > (SELECT AVG(Population) FROM city) THEN 1 END) AS Number
FROM 
  city
GROUP BY 
  District
```
Returned 1367 rows [['', 0], ['ARMM', 0], ['Abhasia [Aphazeti]', 0]]; gold 539 rows [[1, 'Abidjan'], [1, 'Abu Dhabi'], [1, 'Adana']]

**dev 439 (wta_1, easy)** Find the highest rank of losers in all matches.

```sql
-- gold
SELECT min(loser_rank) FROM matches
-- predicted
SELECT MAX(loser_rank) AS highest_rank
FROM matches
```
Returned 1 rows [[112]]; gold 1 rows [[1]]

**dev 447 (wta_1, hard)** List the names of all winners who played in both 2013 and 2016.

```sql
-- gold
SELECT winner_name FROM matches WHERE YEAR  =  2013 INTERSECT SELECT winner_name FROM matches WHERE YEAR  =  2016
-- predicted
SELECT DISTINCT T1.winner_name
FROM matches AS T1
JOIN rankings AS T2 ON T1.winner_id = T2.player_id
WHERE T2.ranking_date BETWEEN '2013-01-01' AND '2013-12-31'
AND T2.ranking_date BETWEEN '2016-01-01' AND '2016-12-31'
AND T1.year = 2013
AND T1.year = 2016
```
Returned 0 rows []; gold 5 rows [['Angelique Kerber'], ['Petra Kvitova'], ['Sara Errani']]

**dev 448 (wta_1, hard)** What are the names of players who won in both 2013 and 2016?

```sql
-- gold
SELECT winner_name FROM matches WHERE YEAR  =  2013 INTERSECT SELECT winner_name FROM matches WHERE YEAR  =  2016
-- predicted
SELECT DISTINCT T1.winner_name
FROM matches AS T1
JOIN rankings AS T2 ON T1.winner_id = T2.player_id
WHERE T2.ranking_date BETWEEN '2013-01-01' AND '2013-12-31' AND T2.ranking_date BETWEEN '2016-01-01' AND '2016-12-31'
AND T1.year IN (2013, 2016)
AND T1.winner_name NOT LIKE '%Williams%'
```
Returned 0 rows []; gold 5 rows [['Angelique Kerber'], ['Petra Kvitova'], ['Sara Errani']]

**dev 464 (wta_1, hard)** What is the name of the winner who has won the most matches, and how many rank points does this player have?

```sql
-- gold
SELECT winner_name ,  winner_rank_points FROM matches GROUP BY winner_name ORDER BY count(*) DESC LIMIT 1
-- predicted
SELECT 
  p.first_name, 
  p.last_name, 
  r.ranking_points
FROM 
  players p
JOIN 
  rankings r ON p.player_id = r.player_id
WHERE 
  r.ranking = (SELECT MAX(ranking) FROM rankings)
GROUP BY 
  p.first_name, p.last_name, r.ranking_points
ORDER BY 
  r.ranking_points DESC
LIMIT 1
```
Returned 1 rows [['Micaela', 'Moroni', 1]]; gold 1 rows [['Angelique Kerber', 3715]]

**dev 479 (wta_1, medium)** Find the total number of tours for each ranking date.

```sql
-- gold
SELECT sum(tours) ,  ranking_date FROM rankings GROUP BY ranking_date
-- predicted
SELECT ranking_date, COUNT(tours) AS total_tours
FROM rankings
GROUP BY ranking_date
```
Returned 1504 rows [[19870119, 1], [19870126, 1], [19870202, 1]]; gold 1504 rows [[0, 19870119], [0, 19870126], [0, 19870202]]

**dev 487 (wta_1, hard)** Find the first name, country code and birth date of the winner who has the highest rank points in all matches.

```sql
-- gold
SELECT T1.first_name ,  T1.country_code ,  T1.birth_date FROM players AS T1 JOIN matches AS T2 ON T1.player_id  =  T2.winner_id ORDER BY T2.winner_rank_points DESC LIMIT 1
-- predicted
SELECT T1.first_name, T1.country_code, T1.birth_date
FROM players AS T1
JOIN rankings AS T2 ON T1.player_id = T2.player_id
WHERE T2.ranking_points = (SELECT MAX(ranking_points) FROM rankings)
```
Returned 3 rows [['Serena', 'USA', 19810926], ['Serena', 'USA', 19810926], ['Serena', 'USA', 19810926]]; gold 1 rows [['Serena', 'USA', 19810926]]

**dev 488 (wta_1, hard)** What is the first name, country code, and birth date of the player with the most winner rank points across all matches?

```sql
-- gold
SELECT T1.first_name ,  T1.country_code ,  T1.birth_date FROM players AS T1 JOIN matches AS T2 ON T1.player_id  =  T2.winner_id ORDER BY T2.winner_rank_points DESC LIMIT 1
-- predicted
SELECT T1.first_name, T1.country_code, T1.birth_date
FROM players AS T1
JOIN matches AS T2
ON T1.player_id = T2.winner_id
WHERE T2.winner_rank_points = (SELECT MAX(winner_rank_points) FROM matches)
```
Returned 3 rows [['Serena', 'USA', 19810926], ['Serena', 'USA', 19810926], ['Serena', 'USA', 19810926]]; gold 1 rows [['Serena', 'USA', 19810926]]

