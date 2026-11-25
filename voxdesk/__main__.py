from .app import main

if __name__ == "__main__":  # guard: the spawned worker re-imports this module
    raise SystemExit(main())
