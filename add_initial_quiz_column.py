"""
Migration script to add initial_quiz_completed column to users table
Run this script once to update your database schema
"""
from sqlalchemy import text
from app.database import engine
from app.models import Base

def add_initial_quiz_column():
    """Add initial_quiz_completed column to users table if it doesn't exist"""
    try:
        with engine.connect() as conn:
            # Check if column already exists
            result = conn.execute(text("""
                SELECT column_name 
                FROM information_schema.columns 
                WHERE table_name='users' AND column_name='initial_quiz_completed'
            """))
            
            if result.fetchone():
                print("[OK] Column 'initial_quiz_completed' already exists in users table")
                return True
            
            # Add the column
            print("[INFO] Adding 'initial_quiz_completed' column to users table...")
            conn.execute(text("""
                ALTER TABLE users 
                ADD COLUMN initial_quiz_completed BOOLEAN DEFAULT FALSE
            """))
            conn.commit()
            print("[OK] Successfully added 'initial_quiz_completed' column to users table")
            return True
            
    except Exception as e:
        print(f"[ERROR] Error adding column: {str(e)}")
        print(f"[ERROR] Error details: {type(e).__name__}")
        import traceback
        traceback.print_exc()
        return False

if __name__ == "__main__":
    print("[INFO] Running database migration to add initial_quiz_completed column...")
    if add_initial_quiz_column():
        print("[OK] Migration completed successfully!")
    else:
        print("[ERROR] Migration failed. Please check the error above.")
        exit(1)

