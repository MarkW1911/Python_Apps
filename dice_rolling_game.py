import random
cash = int()
Out_of_Cash = False
while True:
    choice = input('Roll the dice? (y/n): ').lower()
    if choice == 'y':
        roll = 1
        die1 = random.randint(1,6)
        die2 = random.randint(1,6)
        new_dice_total = int(die1) + int(die2)
        print(f'({die1}, {die2})')
        roll += 1
        if new_dice_total == 7 or new_dice_total == 11:
            cash += 10
            print(f'Winner Winnner, Chicken Dinner! \nYou have ${cash}')
        else:
            while roll > 1:
                print(f'Your Point is: {new_dice_total}')
                roll_again = input('Roll Again? (y/n):').lower()
                if roll_again == 'y':
                    point = new_dice_total
                    die1 = random.randint(1,6)
                    die2 = random.randint(1,6)
                    point_dice_total = int(die1) + int(die2)
                    print(f'({die1}, {die2})')
                    print(f'You Rolled a {point_dice_total}. \nYour Point is: {point}')
                    if point_dice_total == 7 or point_dice_total == 11:
                        cash -= 10
                        if cash <= 0:
                            print('Sorry, you lose.')
                            print('Better Luck Next Time')
                            Out_of_Cash = True
                            break
                        else: 
                            print(f'Sorry, you lose. \nYou have ${cash} remaining')
                            break
                    elif point == point_dice_total:
                        cash += 10
                        print(f'Winner Winner, Chicken Dinner! \nYou now have ${cash}')
                        break
                elif roll_again == 'n':
                    Out_of_Cash = True
                else:
                    print('Invalid choice!')
                    
        if Out_of_Cash == True:
            break

    elif choice == 'n':
        print('Thanks for playing!')
        break
    else:
        print('Invalid choice!')
    
    
