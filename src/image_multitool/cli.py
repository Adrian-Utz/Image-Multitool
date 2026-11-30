"""
This is the multitool! This file will allow you to do multiple things. See the change log for new additions.
This program will automatically create a __pycache__ folder with a compiled version of this code. You can delete it if you need to.
It is just to make it faster next time you run it.
I plan on making this a robust python tool you can use for file management.

Change Log:
Merged list_jpg_files into this file. Added option to run it. Added the file search function. Also added the Copy function to the search.
Updated the manual search input to allow multiple searches at once. Moved the folder creation into the if statement.
Updated the list_files_by_extension def to make it more robust, and it can handle more file types now.
Added Image formatting and conversion compatibility.
Added ranaming with an excel table.
Added the comparing txt and excel files. To find missing photos.
Added comments, fixed the numbering menu. Added a Return prompt
Added the Excel Image Downloader. This will download images from URLs in an Excel file. 
You can select which columns to use for the URLs. It will also use multithreading to speed up the downloads.
Added the folder comparison tool. This will compare two folders and find the differences between them. 
It will print out the files that are in one folder but not in the other. You can also choose to ignore file extensions when comparing.
Took out all the functions in this file and put them in their own files. This makes it easier to read and maintain. 
Thought about making a GUI for it but I think the command line is fine for now. Maybe in the future I will add a GUI option. 
I coded a basic GUI but it was a pain to get it to work with the progress bars and the output. I will save it for a future update when I have more time to work on it.
Removed the GUI from this file and created a seperate GUI and EXE file.

Written by: AJ Utz
Written on: 12/3/2025
Last Update: 11/30/2026
"""


def main_menu():

    RETURN_PROMPT = "\nPress Enter to return to the main menu..."

    while True:
        print("\n            File Tools Menu           ")
        print("┌──────────────────────────────────────┐")
        print("│ 0. Exit                              │")
        print("│ 1. Count files by extension          │")
        print("│ 2. List filenames                    │")
        print("│ 3. Search and Copy files             │")
        print("│ 4. Image reformatting / conversion   │")
        print("│ 5. Image optimization                │")
        print("│ 6. Image quality grader              │")
        print("│ 7. Excel Renaming Tool               │")
        print("│ 8. TXT <-> Excel Compare Tool        │")
        print("│ 9. Excel Image Downloader            │")
        print("│ 10. Folder Comparison Tool           │")
        print("│ 11. Backup Tool                      │")
        print("│ 12. File Organization                │")
        print("└──────────────────────────────────────┘")

        choice = input("Select an option (0-12): ").strip()

        """If you are running the CLI make sure you have all requirements, and files in one folder."""
        if choice == "0":
            print("Exiting the program. Goodbye!")
            break

        elif choice == "1":
            from image_multitool.tools.files import count_files_by_extension

            folder = input("Enter folder path to count: ").strip()
            if folder:
                include = input("Include subfolders? (y/n): ").strip().lower() == "y"
                count_files_by_extension.count_files_by_extension(folder, include_subfolders=include, use_tqdm=True)
            input(RETURN_PROMPT)

        elif choice == "2":
            from image_multitool.tools.files import list_files_by_extension

            folder = input("Enter folder path to list files from: ").strip()
            if folder:
                extensions = input("Enter extensions (comma separated, e.g. jpg,png) [jpg]: ").strip() or "jpg"
                extensions = [extension.strip() for extension in extensions.split(",") if extension.strip()]
                include = input("Include subfolders? (y/n): ").strip().lower() == "y"
                save_txt = input("Export the filenames to a .txt file? (y/n): ").strip().lower() == "y"
                txt_file = None
                if save_txt:
                    txt_file = input("Enter the path to save the .txt file to: ").strip()
                    if not txt_file:
                        print("No path entered; skipping export.")
                        save_txt = False
                list_files_by_extension.list_files_by_extension(
                    folder, extensions, include_subfolders=include, use_tqdm=True,
                    save_txt=save_txt, txt_file=txt_file
                )
            input(RETURN_PROMPT)

        elif choice == "3":
            from image_multitool.tools.files import search_files

            search_files.search_files()
            input(RETURN_PROMPT)

        elif choice == "4":
            from image_multitool.tools.images import image_reformatting

            image_reformatting.run_image_reformatter()
            input(RETURN_PROMPT)

        elif choice == "5":
            from image_multitool.tools.images import image_optimization

            image_optimization.run_image_optimizer()
            input(RETURN_PROMPT)

        elif choice == "6":
            from image_multitool.tools.images import image_quality_grader

            image_quality_grader.run_image_quality_grader()
            input(RETURN_PROMPT)

        elif choice == "7":
            from image_multitool.tools.excel import rename_wt_excel

            rename_wt_excel.run_excel_image_sku_tool()
            input(RETURN_PROMPT)

        elif choice == "8":
            from image_multitool.tools.excel import compare_txt_to_excel

            compare_txt_to_excel.run_txt_excel_compare()
            input(RETURN_PROMPT)
        
        elif choice == "9":
            from image_multitool.tools.excel import web_downloading

            web_downloading.run_excel_image_downloader()
            input(RETURN_PROMPT)

        elif choice == "10":
            from image_multitool.tools.folders import folder_compare

            folder_compare.run_folder_compare()
            input(RETURN_PROMPT)

        elif choice == "11":
            from image_multitool.tools.files import create_backup

            create_backup.backup_selected_files()
            input(RETURN_PROMPT)

        elif choice == "12":
            from image_multitool.tools.folders import file_organization

            file_organization.run_file_organization()
            input(RETURN_PROMPT)
            
        else:
            print("Invalid choice — please enter 0-12.")
