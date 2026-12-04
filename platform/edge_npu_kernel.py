"""Standard IPython kernel plus accelerator admission, without changing notebooks."""
def main():
    from edge_runtime_cache import install as install_cache
    install_cache()
    from ipykernel.kernelapp import IPKernelApp
    app=IPKernelApp.instance();app.initialize()
    from edge_npu_runtime import install
    install(app.shell)
    app.start()


if __name__=='__main__':
    main()
