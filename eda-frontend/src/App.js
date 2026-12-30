/* eslint-disable react/prop-types */
import React, { useEffect, useState } from 'react'
import { HashRouter, Switch, Route, Redirect } from 'react-router-dom'
import CircularProgress from '@material-ui/core/CircularProgress'
import ModelBuilder from './components/ModelBuilder/ModelBuilder'

import Navbar from './components/Shared/Navbar'
import Home from './pages/Home'
import Login from './pages/Login'
import NotFound from './pages/NotFound'
import SchematicEditor from './pages/SchematiEditor'
import CircuitViewer from './pages/CircuitViewer'

import Simulator from './pages/Simulator'
import VerilogSimulator from './pages/VerilogSimulator'
import Gallery from './pages/Gallery'
import PublicProjects from './pages/Projects'
import Dashboard from './pages/Dashboard'
import SignUp from './pages/signUp'
import ResetPassword from './pages/ResetPassword/Initiation'
import ResetPasswordConfirm from './pages/ResetPassword/Confirmation'
import ChangePassword from './pages/Account/ChangePassword'
import Submissions from './pages/SubmissionPage'
import LTISetup from './pages/LTISetup'
import Analytics from './pages/AnalyticsPage'
import { useSelector, useDispatch } from 'react-redux'
import { loadUser } from './redux/actions/index'
import ProjectPage from './pages/ProjectPage'

// Controls Private routes, this are accessible for authenticated users.  [ e.g : dashboard ]
// and restricted routes disabled for authenticated users. [ e.g : login , signup ]
function PrivateRoute ({ component: Component, ...rest }) {
  const auth = useSelector(state => state.authReducer)
  const [count, setcount] = useState(0)
  const dispatch = useDispatch()
  useEffect(() => {
    dispatch(loadUser())
  }, [dispatch])

  if (count === 0) {
    setcount(1)
    dispatch(loadUser())
  }

  return <Route {...rest} render={props => {
    if (auth.isLoading) {
      return <CircularProgress style={{ margin: '50vh 50vw' }} />
    } else if (!auth.isAuthenticated) {
      return <Redirect to="/login" />
    } else {
      return <Component {...props} />
    }
  }} />
}

// Public routes accessible to all users. [ e.g. editor, gallery ]
function PublicRoute ({ component: Component, restricted, nav, ...rest }) {
  const auth = useSelector(state => state.authReducer)
  const dispatch = useDispatch()

  useEffect(() => dispatch(loadUser()), [dispatch])

  return <Route {...rest} render={props => {
    if (auth.isLoading) {
      return <CircularProgress style={{ margin: '50vh 50vw' }} />
    } else if (auth.isAuthenticated && restricted) {
      return <Redirect to="/dashboard" />
    } else if (nav) {
      return (<><Navbar /><Component {...props} /></>)
    } else {
      return <Component {...props} />
    }
  }} />
}

class ErrorBoundary extends React.Component {
  constructor(props) {
    super(props);
    this.state = { hasError: false, error: null, info: null };
  }

  static getDerivedStateFromError(error) {
    return { hasError: true, error };
  }

  componentDidCatch(error, info) {
    console.error("ErrorBoundary caught an error", error, info);
    this.setState({ info });
  }

  render() {
    if (this.state.hasError) {
      return (
        <div style={{ padding: 20, background: '#f8d7da', color: '#721c24', minHeight: '100vh', width: '100vw' }}>
          <h2>Something went wrong in the React App.</h2>
          <pre style={{ whiteSpace: 'pre-wrap' }}>{this.state.error && this.state.error.toString()}</pre>
          <pre style={{ whiteSpace: 'pre-wrap', fontSize: '12px' }}>{this.state.info && this.state.info.componentStack}</pre>
        </div>
      );
    }
    return this.props.children;
  }
}

function App () {
  return (
    // Handles Routing for an application
    <ErrorBoundary>
      <HashRouter>
        <Switch>
          <PublicRoute exact path="/login" restricted={true} nav={false} component={Login} />
          <PublicRoute exact path="/signup" restricted={true} nav={false} component={SignUp} />
          <PublicRoute exact path="/reset-password" restricted={true} nav={false} component={ResetPassword} />
          <PublicRoute exact path="/password/reset/confirm/:id/:token" restricted={true} nav={false} component={ResetPasswordConfirm} />
          <PublicRoute exact path="/" restricted={false} nav={true} component={Home} />
          {localStorage.getItem('esim_auth_token') !== null
            ? <PublicRoute exact path="/editor" restricted={false} nav={false} component={SchematicEditor} />
            : <Route path="/editor" component={SchematicEditor} />
          }
          <PublicRoute exact path="/view/:saveId/:version/:branch" restricted={false} nav={false} component={CircuitViewer} />
          <PublicRoute exact path="/project" restricted={false} nav={true} component={ProjectPage} />
          <PublicRoute exact path="/simulator/ngspice" restricted={false} nav={true} component={Simulator} />
          <PublicRoute exact path="/simulator/hdl" restricted={false} nav={true} component={VerilogSimulator} />
          <PublicRoute exact path="/gallery" restricted={false} nav={true} component={Gallery} />
          <PublicRoute exact path="/projects" restricted={false} nav={true} component={PublicProjects} />
          <PrivateRoute path="/dashboard" component={Dashboard} />
          <PrivateRoute path="/submission" component={Submissions} />
          <PrivateRoute path="/lti" component = {LTISetup} />
          <PrivateRoute path="/analytics" component={Analytics} />
          <PrivateRoute path="/account/change_password" component={ChangePassword} />
          <PublicRoute exact path="/model-builder" restricted={false} nav={true} component={ModelBuilder} />
          <PublicRoute restricted={false} nav={true} component={NotFound} />
        </Switch>
      </HashRouter>
    </ErrorBoundary>
  )
}

export default App
