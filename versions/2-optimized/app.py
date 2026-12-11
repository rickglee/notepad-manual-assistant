if __name__ == '__main__':
    import sys
    if len(sys.argv)==3 and sys.argv[1]=='--self-test':
        import os
        os.environ['QT_QPA_PLATFORM']='offscreen'
        from npp_assistant.selftest import run
        sys.exit(run(sys.argv[2]))
    else:
        from npp_assistant.ui import main
        main()
