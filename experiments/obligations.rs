//! Synthetic stress case. Distinct type paths amplify a small application's
//! auto-trait graph without adding runtime work or third-party dependencies.
#![allow(dead_code)]
use std::{future::Future, marker::PhantomData, sync::Arc};

struct Left<T>(PhantomData<T>);
struct Right<T>(PhantomData<T>);
struct Leaf<T>(PhantomData<T>);
macro_rules! level {
    ($name:ident, $child:ident) => {
        struct $name<T> {
            left: $child<Left<T>>,
            right: $child<Right<T>>,
        }
    };
}
level!(L1, Leaf);
level!(L2, L1);
level!(L3, L2);
level!(L4, L3);
level!(L5, L4);
level!(L6, L5);
level!(L7, L6);
level!(L8, L7);
level!(L9, L8);
level!(L10, L9);
level!(L11, L10);

struct Application(L11<()>);
trait Handler: Send + Sync {
    fn read(&self) -> usize;
}
impl Handler for Application {
    fn read(&self) -> usize {
        42
    }
}
#[cfg(all(concrete, erased))]
compile_error!("choose only one of --cfg concrete or --cfg erased");
#[cfg(not(any(concrete, erased)))]
compile_error!("pass --cfg concrete or --cfg erased");
#[cfg(erased)]
type Inner = dyn Handler;
#[cfg(concrete)]
type Inner = Application;

fn assert_send(_: impl Future<Output = usize> + Send) {}

macro_rules! adapter {
    ($name:ident) => {
        struct $name(Arc<Inner>);
        impl $name {
            fn new(app: Arc<Application>) -> Self {
                Self(app)
            }
            fn run<'a>(&'a self)
            where
                Self: 'a,
            {
                assert_send(async move {
                    std::future::ready(()).await;
                    self.0.read()
                });
            }
        }
    };
}
adapter!(Audit);
adapter!(Metrics);
adapter!(Public);
adapter!(Admin);
adapter!(Retry);
adapter!(Trace);
adapter!(Queue);
adapter!(Health);
